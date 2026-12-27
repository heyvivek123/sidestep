// Whether the volume of one app on a Mac can be its own, also while a call makes macOS turn the other apps down.
// An app plays a tone into BlackHole, where it can be heard again. Run by .github/workflows/mixer.yml.
#import <AVFoundation/AVFoundation.h>
#import <CoreAudio/AudioHardwareTapping.h>
#import <CoreAudio/CATapDescription.h>
#import <CoreAudio/CoreAudio.h>
#include <stdatomic.h>

static AudioObjectPropertyAddress at(AudioObjectPropertySelector what) {
  return (AudioObjectPropertyAddress){what, kAudioObjectPropertyScopeGlobal, 0};
}
static AudioObjectID mainOutput(void) {
  AudioObjectID found = 0; UInt32 size = 4; AudioObjectPropertyAddress a = at(kAudioHardwarePropertyDefaultOutputDevice);
  AudioObjectGetPropertyData(kAudioObjectSystemObject, &a, 0, NULL, &size, &found);
  return found;
}
static AudioObjectID process(pid_t pid) {
  AudioObjectID found = 0; UInt32 size = 4; AudioObjectPropertyAddress a = at(kAudioHardwarePropertyTranslatePIDToProcessObject);
  AudioObjectGetPropertyData(kAudioObjectSystemObject, &a, sizeof pid, &pid, &size, &found);
  return found;
}

// How loud the tone is
typedef struct { double s, c, all; long n; } Ear;
static void listen(Ear *ear, const AudioBufferList *in, int buffer, double rate) {
  if (!in->mNumberBuffers) return;
  const AudioBuffer *b = &in->mBuffers[buffer < 0 ? in->mNumberBuffers - 1 : buffer];
  const float *x = b->mData; int channels = b->mNumberChannels;
  if (!x) return;
  for (UInt32 i = 0; i < b->mDataByteSize / 4 / channels; i++, ear->n++) {
    double w = 2 * M_PI * 440 * ear->n / rate;
    ear->s += x[i * channels] * sin(w); ear->c += x[i * channels] * cos(w); ear->all += x[i * channels] * x[i * channels];
  }
}
static double level(Ear e) { return e.n ? 20 * log10(2 * hypot(e.s, e.c) / e.n + 1e-9) : -180; }

static Ear room, taken;
static AudioDeviceIOProcID roomProc, mixProc;
static AudioObjectID tap, mix;
static float gain = 1;

static void check(OSStatus status, const char *what) {
  if (status) { printf("%s failed: %d\n", what, (int)status); fflush(stdout); }
}
static void measure(const char *when) {
  sleep(2);
  room = taken = (Ear){0};
  sleep(2);
  printf("%-52s heard %7.1f dB   taken %7.1f dB   (%ld, %ld)\n", when, level(room), level(taken), room.n, taken.n);
  fflush(stdout);
}
static void own(pid_t pid) {
  CATapDescription *d = [[CATapDescription alloc] initStereoMixdownOfProcesses:@[@(process(pid))]];
  d.name = @"try"; d.privateTap = YES; d.muteBehavior = CATapMutedWhenTapped;
  check(AudioHardwareCreateProcessTap(d, &tap), "tap");
  CFStringRef uid = NULL; UInt32 size = sizeof uid; AudioObjectPropertyAddress a = at(kAudioDevicePropertyDeviceUID);
  AudioObjectGetPropertyData(mainOutput(), &a, 0, NULL, &size, &uid);
  NSDictionary *about = @{@"name": @"try", @"uid": NSUUID.UUID.UUIDString, @"private": @YES, @"stacked": @NO, @"tapautostart": @YES,
    @"master": (__bridge NSString *)uid, @"subdevices": @[@{@"uid": (__bridge NSString *)uid}], @"taps": @[@{@"uid": d.UUID.UUIDString, @"drift": @YES}]};
  check(AudioHardwareCreateAggregateDevice((__bridge CFDictionaryRef)about, &mix), "device");
  check(AudioDeviceCreateIOProcIDWithBlock(&mixProc, mix, NULL, ^(const AudioTimeStamp *n, const AudioBufferList *in, const AudioTimeStamp *t, AudioBufferList *out, const AudioTimeStamp *o) {
    listen(&taken, in, -1, 48000);
    for (UInt32 i = 0; i < out->mNumberBuffers; i++) memset(out->mBuffers[i].mData, 0, out->mBuffers[i].mDataByteSize);
    if (!in->mNumberBuffers || !out->mNumberBuffers) return;
    const AudioBuffer *from = &in->mBuffers[in->mNumberBuffers - 1]; AudioBuffer *to = &out->mBuffers[0];
    UInt32 f = from->mNumberChannels, c = to->mNumberChannels, frames = MIN(from->mDataByteSize / 4 / f, to->mDataByteSize / 4 / c);
    for (UInt32 i = 0; i < frames; i++) for (UInt32 k = 0; k < MIN(c, 2); k++) ((float *)to->mData)[i * c + k] = gain * ((float *)from->mData)[i * f + MIN(k, f - 1)];
  }), "io");
  check(AudioDeviceStart(mix, mixProc), "start");
}
static void giveBack(void) {
  AudioDeviceStop(mix, mixProc); AudioDeviceDestroyIOProcID(mix, mixProc);
  AudioHardwareDestroyAggregateDevice(mix); AudioHardwareDestroyProcessTap(tap);
}
static NSTask *run(NSString *path, NSArray *arguments) {
  NSTask *task = [NSTask new]; task.executableURL = [NSURL fileURLWithPath:path]; task.arguments = arguments;
  [task launchAndReturnError:nil];
  return task;
}

int main(int argc, const char **argv) {
  @autoreleasepool {
    if (argc > 1 && !strcmp(argv[1], "call")) { // as FaceTime does: Apple's voice processing, with a quiet voice of its own
      AVAudioEngine *engine = [AVAudioEngine new]; NSError *e = nil;
      if (![engine.inputNode setVoiceProcessingEnabled:YES error:&e]) { printf("no voice processing: %s\n", e.description.UTF8String); return 1; }
      [engine.inputNode installTapOnBus:0 bufferSize:1024 format:nil block:^(AVAudioPCMBuffer *b, AVAudioTime *t) {}];
      (void)engine.mainMixerNode;
      BOOL ok = [engine startAndReturnError:&e];
      printf("call: %s\n", ok ? "on" : e.description.UTF8String); fflush(stdout);
      sleep(600);
      return 0;
    }
    AudioObjectID device = mainOutput();
    check(AudioDeviceCreateIOProcIDWithBlock(&roomProc, device, NULL, ^(const AudioTimeStamp *n, const AudioBufferList *in, const AudioTimeStamp *t, AudioBufferList *out, const AudioTimeStamp *o) {
      listen(&room, in, 0, 48000);
    }), "ear");
    check(AudioDeviceStart(device, roomProc), "ear start");
    NSTask *movie = run(@"/usr/bin/afplay", @[@(argv[1])]);
    NSString *me = NSBundle.mainBundle.executablePath;
    measure("the app alone");
    own(movie.processIdentifier); measure("through us"); gain = .25; measure("through us, turned down to a quarter"); gain = 1; giveBack();
    measure("given back");
    NSTask *call = run(me, @[@"call"]); sleep(2);
    measure("the app during a call");
    own(movie.processIdentifier); measure("through us during a call"); gain = 4; measure("through us during a call, four times as loud"); gain = 1;
    [call terminate]; [call waitUntilExit];
    measure("through us, after the call"); giveBack();
    measure("given back");
    own(movie.processIdentifier); measure("through us before a call"); call = run(me, @[@"call"]); sleep(2); measure("and when the call begins"); giveBack();
    [call terminate]; [movie terminate];
  }
}
