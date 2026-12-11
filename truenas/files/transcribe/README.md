# Transcribe a recording on Erebus

From the repository root, upload the recording over SSH.

```sh
truenas/files/transcribe/submit "/path/to/recording.m4a"
```

Wait for a job ID. After that, you can disconnect or turn off the Mac.
Erebus processes one job at a time. It uses sherpa-onnx for speaker labels
across the recording and faster-whisper for speech recognition. Magnitude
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
restart, pending jobs resume. A job interrupted during local recognition starts
recognition again. If a job fails, read its status. After correcting the cause,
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
