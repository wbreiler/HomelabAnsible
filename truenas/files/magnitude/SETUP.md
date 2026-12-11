# Magnitude on Erebus

Magnitude serves local models through a web app and an OpenAI-compatible API.
The TrueNAS app uses a pinned image and the selected NVIDIA GPU. It reads
existing GGUF files from the models dataset through a read-only mount. Its
Docker volume keeps downloaded models, settings, and caches.

## Connect from another device

On the private network, open the configured Magnitude HTTPS name in your
browser. Sign in with the existing Magnitude network key. The OpenAI API uses
the same hostname with the path `/inference/v1`.

To deploy this route, set both proxy variables below, then reapply the app.
Add the private app address and port `10100` to the
[local HTTPS proxy and DNS configuration](../../../proxmox/docs/local-services.md).
Use the HTTPS name on your devices so the browser encrypts the sign-in key.

## Connect through SSH

1. Open a tunnel to Erebus.

   ```sh
   ssh -N -p 2747 -i ~/.ssh/erebus.pub \
     -L 127.0.0.1:10100:127.0.0.1:10100 root@10.10.10.7
   ```

2. Open [the Magnitude web app](http://127.0.0.1:10100).
3. Sign in with the Magnitude network key.

The OpenAI base URL is `http://127.0.0.1:10100/inference/v1`. Use the same
network key as the API key. Use the model ID from `GET /models`. The old
llama.cpp URL and model alias differ from the Magnitude URL and model IDs.
Erebus serves Qwen4 as `local:qwen4-35b-a3b-uncensored-v2-iq2_xs:54ee070d2697`.

## Deploy or reapply

Use the existing TrueNAS inventory. Store the variables in Ansible Vault or
an ignored, mode-`0600` file such as `artifacts/magnitude-vars.json`.

| Variable | Value |
| --- | --- |
| `magnitude_models_dir` | Existing models directory, such as `/mnt/gaia/models` |
| `magnitude_gpu_id` | GPU UUID from `nvidia-smi -L` |
| `magnitude_network_key` | Stable secret from `openssl rand -hex 32` |
| `magnitude_proxy_bind_address` | Optional private TrueNAS app address for the reverse proxy |
| `magnitude_proxy_hostname` | HTTPS name the proxy serves, such as `magnitude.example.com` |

1. Back up the TrueNAS configuration with `playbooks/backup.yml`.
2. Run the check command from `truenas/`.
3. Apply the app with the mutation gate.
4. Repeat the apply command and check for `changed=0`.
5. Verify a chat completion through the tunnel.

```sh
ansible-playbook playbooks/magnitude.yml -e @artifacts/magnitude-vars.json --check
ansible-playbook playbooks/magnitude.yml -e @artifacts/magnitude-vars.json -e truenas_allow_changes=true
```

On Erebus, check the selected GPU and imported files with these commands.

```sh
docker exec ix-magnitude-magnitude-1 magnitude hardware
docker exec ix-magnitude-magnitude-1 magnitude models list --all
```

The first request can take several minutes while Magnitude prepares kernels.
On Erebus, the Qwen3-14B file is truncated. The Qwen2.5-Coder file has
inconsistent GGUF split metadata. Magnitude skips both files.

### Qwen4 model storage

The existing Proxmox Qwen4 model needs storage calibration on Erebus.
Magnitude could not create its calibration lock in the read-only folder.
Use a writable folder in the app volume for this model.

1. Obtain the GGUF and verify its SHA-256 against the [Proxmox model pin](../../../proxmox/roles/qwen_server/defaults/main.yml).
2. Copy the verified GGUF into `/data/local-gguf` as UID 1000.
3. Register this folder with Magnitude.

   ```sh
   docker exec ix-magnitude-magnitude-1 magnitude models folders add /data/local-gguf
   ```

4. Verify that `magnitude models list` finds one copy of Qwen4.
5. Verify a Qwen4 completion before stopping the Proxmox service.

The app volume must persist across app updates. Keep the original model
available for recovery if you recreate the volume.

On 2026-12-06, Qwen3.5 4B, Qwen3.5 9B, and Qwen4 35B returned chat
completions over the SSH tunnel. Qwen4 took about six minutes on its first
successful load. It also returned a completion after the Proxmox service stopped.

Use **Apps → Magnitude → Stop** in TrueNAS to stop inference and preserve
the app volume. If you need the Proxmox fallback, use the
[Qwen4 guide](../../../proxmox/README.md#qwen4-inference-server).

## RTX 5050 dashboard

Open **GPU dashboard** in Transcript Studio. The authenticated page at `/gpu`
shows whole-card utilization, VRAM, power and temperature every five seconds.
The table shows the eight latest completed local Magnitude requests, including
the model, output tokens, output tokens per generation second and first-token
latency. The timestamps distinguish past throughput from current GPU activity.

The Studio playbook installs a TrueNAS post-init hook and starts the same
unprivileged systemd sampler immediately. It runs without networking and reads
Magnitude's serving-usage database with SQLite in read-only mode. Studio mounts
only its metrics snapshot from `/run/homelab-magnitude-metrics`. Five minutes
of utilization history and the eight latest observed Whisper section timings
are retained in the runtime snapshot. Hover, tap, or use the arrow keys on the
chart to inspect a sample. Whisper speed uses the source audio duration divided
by the time from its decoding status to the saved checkpoint. The sampler skips
sections whose decoding start it did not observe. For a shorter final section,
Studio reads the recording’s media duration.

Deploy changes to the sampler and dashboard assets with
`playbooks/gpu-dashboard.yml` from the TrueNAS project. The scoped playbook
accepts check mode and the standard mutation gate. It leaves both
transcription processes running.

### Whisper and Qwen handoff

The Magnitude playbook builds the Linux inference proxy with Go on the
controller. Deploy Magnitude before either Whisper worker. The proxy fronts
the pinned native inference engine on loopback. Magnitude owns the public API,
UI, and authentication. Verify the native startup handshake during upgrades.

One local request or Whisper recording holds the GPU at a time. A waiting
Whisper worker connects to the private Unix socket. At handoff, the proxy
stops resident model instances and passes a kernel lock to the CUDA child.
After the child exits, the next Qwen request can load its model. Clients that
wait for a long recording need a request timeout long enough to receive the
result. Studio displays the owner and the waiting counts on the GPU dashboard.
Cloud transcription and cloud summaries run independently of the queue.
