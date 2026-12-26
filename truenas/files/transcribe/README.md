# Transcribe a recording on Erebus

From the repository root, upload the recording over SSH.

```sh
truenas/files/transcribe/submit "/path/to/recording.m4a"
```

Wait for a job ID. After that, you can disconnect or turn off the Mac.
Erebus processes one job at a time. It uses sherpa-onnx for speaker labels
within each section and faster-whisper for speech recognition. Magnitude
on Erebus generates notes from transcript excerpts. The original transcript
keeps the speech model's words, speaker labels, and timestamps.

## Check progress and collect results

Replace the example ID with the one the upload returned. Run these commands on the Mac.

```sh
job=job-EXAMPLE
ssh -p 2747 root@10.10.10.7 "cat /mnt/gaia/appdata/transcribe/jobs/$job/status"
scp -P 2747 "root@10.10.10.7:/mnt/gaia/appdata/transcribe/jobs/$job/transcript.txt" "./$job-transcript.txt"
scp -P 2747 "root@10.10.10.7:/mnt/gaia/appdata/transcribe/jobs/$job/notes.txt" "./$job-notes.txt"
```

The transcript is available before the notes. For segment start and end times
in seconds, retrieve `transcript.json` from the same directory. Speaker labels
identify voices. Overlap and crosstalk can produce wrong labels or `Unknown`.

Jobs and recordings persist under the private appdata directory. After a worker
restart, pending jobs resume. Long jobs resume from the last completed five-minute section. If a job fails, read its status. After correcting the cause,
run this command on Erebus to retry it. The worker reuses a completed transcript.

```sh
touch /mnt/gaia/appdata/transcribe/jobs/job-EXAMPLE/ready
```

## OpenAI fallback

Configure `transcribe_openai_key` in an encrypted Ansible variables file.
Pass that file with `-e @/path/to/encrypted-vars.yml --ask-vault-pass`
on each deployment that uses the key. To allow a specific job to send audio
to OpenAI if local recognition or speaker identification fails, use:

```sh
truenas/files/transcribe/submit --allow-openai "/path/to/recording.m4a"
```

The fallback sends up to ten minutes of mono audio per request. Each request
fits within the 25 MB upload limit. OpenAI assigns speaker labels separately
to each part. The transcript includes the part number and the time from the
start of the recording. Completed cloud parts persist for retries. OpenAI
lists February 26, 2027 as the shutdown date for this diarization model.
See the [OpenAI transcription guide](https://developers.openai.com/api/docs/guides/speech-to-text).

## Deploy

Back up the appliance configuration with the [TrueNAS backup procedure](../../README.md).
Run the following from `truenas/` using the existing protected Magnitude
variables. Set `transcribe_model` to an exact Magnitude chat model ID if
the configured model changes.

```sh
ansible-playbook playbooks/transcribe.yml -e @artifacts/magnitude-vars.json --check
ansible-playbook playbooks/transcribe.yml -e @artifacts/magnitude-vars.json -e truenas_allow_changes=true
```

The worker uses four CPU cores and up to 6 GiB of RAM. It downloads packages
and public speech models on first use. It stores them in its own cache.
The app has no published port. SSH carries CLI uploads. Whisper uses CUDA FP16
on the RTX 5050. Speaker identification uses the CPU. Run the apply command again to check for zero changes.

## Edit a recording in your browser

Open the configured private HTTPS address and sign in as `editor` with the
editor password. Browser uploads and transcription run independently of SSH.
Each browser recording can contain up to two hours of audio and 100 MiB of compressed input.
Studio checks the decoded audio before accepting the upload. It admits one upload at a time.
The pending queue includes paused browser jobs and allows eight jobs and 256 MiB of source files.
Browser comparisons reserve up to 240 minutes of OpenAI transcription in each rolling 24-hour window.
Each uncached request reserves its duration rounded up to a minute, including retries.
The worker resumes waiting jobs when budget becomes available. SSH submissions keep their existing policy.

1. Choose an audio file. Select **Transcribe locally + with OpenAI** to authorize both jobs.
2. Open **Edit passages** to correct speaker names and text. Use a timestamp to hear the original audio.
3. Open **Compare and merge**. Select a passage timestamp in either source to replay just that passage. Use **Go to playback time** to open the section you are listening to. Choose a 30-second section. Each passage belongs to the section containing its start time.
4. Choose **Use local section** or **Use OpenAI section**. To merge, check individual passages in either column and select **Combine checked passages**. Edit the draft and select **Save section**.
5. Use **Export final transcript** to download the saved choices. Sections without a saved choice use available local passages. Export after both jobs finish for complete source coverage.

Open **Summary** after the local transcript finishes. Select **Generate summary** to send the saved text to OpenAI GPT-5.4 mini. The summary uses the same section choices as the final export. Studio displays a matching transcript excerpt beside each generated claim. Review each excerpt before relying on a decision or named owner. Studio keeps the result with the recording. After an edit, select **Update summary** to include it. Opening the tab is free.

For a paused recording, select **Resume transcription** beside its status. Both paused passes continue from their saved checkpoints.

On a phone, use **Recordings** to switch files or add audio. The player stays visible while you read. The section picker remembers your last section for each recording in the same browser tab.

Under **Speakers**, enter a name and select **Add**. The name becomes available in the passage editor for this recording. Assign the name to a passage to teach Studio its voice.

Every recording has a separate editor database. Only names you confirm supply
voice examples. Changing or clearing a name updates that recording's suggestions.
A wording correction changes the text only. Suggestions can be wrong when
voices overlap. Text export includes confirmed labels. The worker keeps the
original transcript and notes. Reopen the recording to continue saved edits.

Long local jobs checkpoint each five-minute section. The GPU worker loads Whisper
once for the unfinished sections of each recording. Each section still gets
independent speaker labels. When all sections have checkpoints, the worker
skips model loading. The editor refreshes every
ten seconds while no passage is open for editing. Anonymous labels in long jobs
include a part number. Confirmed names and voice matching span the recording.

Deploy from `truenas/` after the worker. Set `editor_origin` to the HTTPS origin,
`editor_bind_address` to the private NAS address, and `editor_proxy_address`
to the reverse proxy's actual source IP. Set `editor_openai_key_file` and
`editor_password_file` to protected controller files. The playbook mounts the
key into the comparison and editor services and the password into the editor service.
Configure the private HTTPS listener using the [proxy guide](../../../proxmox/docs/local-services.md).
The editor accepts authenticated requests from that proxy. The proxy must overwrite `X-Real-IP` with its TCP peer address. Ten failed password attempts per client or 60 across clients trigger a 60-second rolling limit. Initial browser password challenges do not consume attempts. It reads the
worker's recordings and cached speaker model. It stores edits and embeddings
under `transcribe/editor-state` on Erebus.

```sh
ansible-playbook playbooks/transcript-editor.yml -e @artifacts/transcript-editor-vars.json --check
ansible-playbook playbooks/transcript-editor.yml -e @artifacts/transcript-editor-vars.json -e truenas_allow_changes=true
```

A confirmed overlapping voice can have its own passage at the same time as another speaker. Edit its words or name in that passage.

### Run a separate OpenAI comparison

A staged comparison job has its own private job directory, title, status,
recording (`audio`), isolated voice clip (`isolated.wav`), and
`comparison.json`. The recording can be a hard link to the source job.
Keep the local worker's `ready` marker out of comparison directories.
Stage references only from the selected recording with user-confirmed names.

```json
{"references":[{"name":"Alex","start":3,"end":8,"isolated":true}],"isolated_offset":37,"isolated_name":"Alex"}
```

Reference times are seconds relative to the selected source. Set `isolated`
to false for samples from the original recording. Supply up to four samples
of 2–10 seconds each. The isolated offset is the clip's start in the recording.

From the Mac, replace JOB_ID and launch the staged job with the key on stdin:

```sh
ssh -T -p 2747 root@10.10.10.7 'docker exec -i ix-transcribe-worker-1 sh -c "exec /cache/uv/environments-v*/worker-*/bin/python /app/compare.py /jobs/JOB_ID --detach"' < ~/.oaikey
```

The detached process holds the key in memory. Successful five-minute requests
are checkpointed. Use the same command to resume after a failure. The comparison
appears as a separate recording in the editor. Reload its library after staging.

The **GPU dashboard** link opens the [RTX 5050 monitor](../magnitude/SETUP.md#rtx-5050-dashboard).
It measures Magnitude requests, including local notes. The dashboard also shows the active GPU owner and waiting requests.
On-demand OpenAI summaries and the parallel OpenAI audio pass run remotely.

## Discord completion ping

The separate Erebus app checks paired browser uploads every 15 seconds. When
both final transcripts exist, it mentions the configured owner with “Your
transcription is ready.” A SQLite receipt prevents another ping on routine
polls or restarts. Previously completed recordings are skipped on first setup.
If Discord accepts a message but the receipt is lost before it is saved, a
retry can produce a duplicate.

Deploy from the TrueNAS project with `playbooks/transcript-notify.yml`. Pass
`transcript_notify_webhook_file` (a private controller file containing the
Discord webhook URL) and `transcript_notify_owner` (the recipient’s numeric
Discord ID as a string) through protected variables. Run check mode, apply
with the usual mutation gate, and verify zero changes on a repeat run.

## Credential rotation

The editor and notifier playbooks use file inode numbers as Compose labels.
An atomic credential replacement recreates the affected service on reconciliation.
A password change leaves the comparison worker alone. An OpenAI key change
also recreates that worker. Wait for active jobs to finish before rotation.
