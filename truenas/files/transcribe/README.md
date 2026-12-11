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
The app has no published port. SSH carries uploads. The GPU remains available
to Magnitude. Run the apply command again to check for zero changes.

## Edit a recording in your browser

The editor runs on Erebus. Open an SSH tunnel from the Mac and leave that
session open while editing. If the tunnel is already open, use the link directly.

```sh
ssh -N -p 2747 -i ~/.ssh/erebus.pub -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:18087:127.0.0.1:18087 root@10.10.10.7
```

1. Open [Transcript Studio](http://127.0.0.1:18087/) and select a recording.
2. Select a timestamp to listen. Select the passage text to edit it.
3. Enter a speaker name and select **Save**. Choose a clear passage with one voice lasting at least 1.5 seconds.
4. Select **Suggestions only** to review similar voices. Open a passage, choose **Use**, then **Save** to confirm it.
5. Select **Export text** to download the saved edits and speaker names for the available passages.

Every recording has a separate editor database. Only names you confirm supply
voice examples. Changing or clearing a name updates that recording's suggestions.
A wording correction changes the text only. Suggestions can be wrong when
voices overlap. Text export includes confirmed labels. The worker keeps the
original transcript and notes. Reopen the recording to continue saved edits.

Long local jobs checkpoint each five-minute section. The editor refreshes every
ten seconds while no passage is open for editing. Anonymous labels in long jobs
include a part number. Confirmed names and voice matching span the recording.

Deploy the loopback-only editor from `truenas/` after the worker. It reads the
worker's recordings and cached speaker model. It stores edits and embeddings
under `transcribe/editor-state` on Erebus.

```sh
ansible-playbook playbooks/transcript-editor.yml --check
ansible-playbook playbooks/transcript-editor.yml -e truenas_allow_changes=true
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
