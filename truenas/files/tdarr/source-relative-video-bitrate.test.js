const assert = require('node:assert/strict');
const test = require('node:test');

const setSourceRelativeVideoBitrate = require('./source-relative-video-bitrate');

function buildArgs({ audioStream, mediaInfoTracks = [] }) {
  const videoStream = {
    index: 0,
    codec_type: 'video',
    outputArgs: [],
    removed: false,
  };

  return {
    inputFileObj: {
      ffProbeData: {
        format: {
          duration: '2704.203',
          bit_rate: '12116350',
        },
        streams: [videoStream, audioStream],
      },
      mediaInfo: { track: mediaInfoTracks },
    },
    variables: {
      ffmpegCommand: {
        streams: [videoStream, audioStream],
      },
    },
    jobLog: () => {},
  };
}

test('uses MediaInfo bitrate when DTS-HD MA omits FFprobe stream bitrate', async () => {
  const args = buildArgs({
    audioStream: {
      index: 1,
      codec_type: 'audio',
      outputArgs: [],
      removed: false,
    },
    mediaInfoTracks: [{
      '@type': 'Audio',
      StreamOrder: '1',
      BitRate: '3522055',
    }],
  });

  await setSourceRelativeVideoBitrate(args);

  assert.deepEqual(args.variables.ffmpegCommand.streams[0].outputArgs, [
    '-b:v:{outputTypeIndex}',
    '6446k',
  ]);
});

test('uses a conservative allowance when retained audio bitrate is unavailable', async () => {
  const args = buildArgs({
    audioStream: {
      index: 1,
      codec_type: 'audio',
      outputArgs: [],
      removed: false,
    },
  });

  await setSourceRelativeVideoBitrate(args);

  assert.deepEqual(args.variables.ffmpegCommand.streams[0].outputArgs, [
    '-b:v:{outputTypeIndex}',
    '6815k',
  ]);
});

test('does not budget audio streams removed by an earlier flow stage', async () => {
  const args = buildArgs({
    audioStream: {
      index: 1,
      codec_type: 'audio',
      bit_rate: '3522055',
      outputArgs: [],
      removed: true,
    },
  });

  await setSourceRelativeVideoBitrate(args);

  assert.deepEqual(args.variables.ffmpegCommand.streams[0].outputArgs, [
    '-b:v:{outputTypeIndex}',
    '9087k',
  ]);
});

test('keeps eligible HEVC frames on the GPU without removing the Main 10 profile or bitrate', async () => {
  const args = buildArgs({ audioStream: { codec_type: 'audio', bit_rate: 128000 } });
  const command = args.variables.ffmpegCommand;
  command.hardwareDecoding = true;
  command.overallInputArguments = [];
  const video = command.streams[0];
  Object.assign(video, {
    codec_name: 'hevc',
    pix_fmt: 'yuv420p10le',
    outputArgs: ['-c:{outputIndex}', 'av1_nvenc', '-profile:v:{outputTypeIndex}', 'main10',
      '-pix_fmt:v:{outputTypeIndex}', 'p010le'],
  });

  await setSourceRelativeVideoBitrate(args);

  assert.deepEqual(command.overallInputArguments, ['-hwaccel', 'cuda', '-hwaccel_output_format', 'cuda']);
  assert.deepEqual(video.outputArgs, [
    '-c:{outputIndex}', 'av1_nvenc', '-profile:v:{outputTypeIndex}', 'main10',
    '-b:v:{outputTypeIndex}', '8991k',
  ]);
  await setSourceRelativeVideoBitrate(args);
  assert.equal(command.overallInputArguments.length, 4);
  assert.equal(video.outputArgs.length, 6);
});

test('keeps software format without an input list and ignores removed video', async () => {
  const args = buildArgs({ audioStream: { codec_type: 'video', removed: true } });
  const command = args.variables.ffmpegCommand;
  command.hardwareDecoding = true;
  const video = command.streams[0];
  Object.assign(video, { codec_name: 'hevc', pix_fmt: 'yuv420p10le',
    outputArgs: ['av1_nvenc', '-pix_fmt:v:{outputTypeIndex}', 'p010le', '-b:v:{outputTypeIndex}', '1k'] });
  await setSourceRelativeVideoBitrate(args);
  assert.deepEqual(video.outputArgs, ['av1_nvenc', '-pix_fmt:v:{outputTypeIndex}', 'p010le', '-b:v:{outputTypeIndex}', '9087k']);
});

test('retains the existing software pixel format for an untested codec or an explicit decoder', async () => {
  for (const [codec, inputArguments] of [['vp9', []], ['hevc', ['-hwaccel', 'auto']]]) {
    const args = buildArgs({ audioStream: { codec_type: 'audio', bit_rate: 128000 } });
    const command = args.variables.ffmpegCommand;
    command.hardwareDecoding = true;
    command.overallInputArguments = [...inputArguments];
    const video = command.streams[0];
    Object.assign(video, {
      codec_name: codec,
      pix_fmt: 'yuv420p10le',
      outputArgs: ['-c:{outputIndex}', 'av1_nvenc', '-pix_fmt:v:{outputTypeIndex}', 'p010le'],
    });
    await setSourceRelativeVideoBitrate(args);
    assert.deepEqual(command.overallInputArguments, inputArguments);
    assert.ok(video.outputArgs.includes('p010le'));
  }
});
