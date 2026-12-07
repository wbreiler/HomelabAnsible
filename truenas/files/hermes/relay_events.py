"""Deliver queued job outcomes through the existing Hermes destination."""
import json
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Relay redirects are forbidden')


def drain(config, deliver):
    opener = build_opener(NoRedirect())

    def post(path):
        request = Request(config['url'] + path, data=b'',
                          headers={'Authorization': 'Bearer ' + config['reader']})
        with opener.open(request, timeout=10) as response:
            return response.read()

    for _ in range(25):
        response = post('/next')
        if not response:
            break
        event_id, message = json.loads(response)
        # Job text cannot request local attachments from the Hermes CLI.
        message = re.sub(r'media:', 'MEDIA：', message, flags=re.IGNORECASE)
        for offset in range(0, len(message), 1650):
            deliver(f'Job notification #{event_id}\n' + message[offset:offset + 1650])
        post(f'/ack/{int(event_id)}')
        print(f'Hermes delivered relay event {int(event_id)}', flush=True)
