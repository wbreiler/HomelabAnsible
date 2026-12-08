"""Deliver queued job outcomes through the existing Hermes destination."""
import json
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Relay redirects are forbidden')


def post(config, path, credential='reader'):
    request = Request(config['url'] + path, data=b'',
                      headers={'Authorization': 'Bearer ' + config[credential]})
    timeout = 20 if path.startswith('/diagnostics/download') else 10
    with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        return response.read()


def safe_message(message):
    # Hermes recognizes media directives in both outbound messages and hook replies.
    return re.sub(r'media:', 'MEDIA：', message, flags=re.IGNORECASE)


def drain(config, deliver):
    for _ in range(25):
        response = post(config, '/next')
        if not response:
            break
        event_id, message = json.loads(response)
        message = safe_message(message)
        for offset in range(0, len(message), 1650):
            deliver(message[offset:offset + 1650])
        post(config, f'/ack/{int(event_id)}')
        print(f'Hermes delivered relay event {int(event_id)}', flush=True)
