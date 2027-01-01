COMB ATLAS    /    Live USB edition

1. Extract the entire generator ZIP. On Windows run Start.cmd.
   Requires Python with Dear PyGui. The bundled PyZMQ extension is
   for Windows x64 Python 3.12+ and was tested on Python 3.14.
2. Connect the opsix over USB and select one of the first three models.
   No MIDI port selection, Sound Librarian or Bonjour is needed.
3. Live USB starts enabled. Launching connects without sending.
   Move a slider, click New scene, or enable Drift. The first edit
   backs up and replaces the unsaved sound. A model or material change
   also loads a complete program. Other changes update its parameters
   in place. Use WRITE on the synth to keep a sound.

Live USB targets only the edit buffer, even if a slot is selected.
Only the three physical models support live USB. Use one generator
window at a time. The worker keeps the newest pending edit, sends
up to 30 updates per second and checks readback during movement and
after you stop. Drift generates up to 20 updates per second. Dragging
a slider stops Drift. Wildness shapes the next random target. Glide
sets transition duration. MIDI performance controls affect notes only.

Switch Live USB off for local editing. Switching it back on loads the
current scene. If verification fails, check the status and toggle Live
USB to reconnect. Panic also disables Live USB. Optional Auto CC (PM)
is for manual MIDI mappings and switches off live USB.

The three physical models passed edit-buffer tests on an original
opsix running 2.0.1 over Microsoft USB RNDIS. USB Backups contains
the previous .performance edit at the first change of a session and
any .op6program slot backups. USB Exports stores manual sends only.
The separate Send to opsix button still works for one-off transfers.

Permanent slot transfer is experimental and has only been simulated.
Back up your library first. Enter a spare number and explicitly select
Replace stored slot. This writes the selected slot instead of the
temporary edit. The switch resets after a transfer. The sender requires
an unambiguous slot lookup, an existing patch backup and a preview
confirming one update. If refused, use edit mode and WRITE instead.
If a transfer times out, check the synth before retrying.

USB network troubleshooting
Check GLOBAL > SYS > USB Network. Use RNDIS on firmware 2.0.1.
Korg recommends NCM from version 3.0. Confirm Windows has an active
network adapter for the opsix. Connect one opsix at a time.
The standalone status check makes no changes:
python opsix_usb.py --check

To send a generated Comb Atlas file to the temporary buffer:
python opsix_usb.py --program "Comb Atlas Native/01 Glass Frosted wire.op6program"

01-06   Glass Tendons
Two close strings feed a wave folder and a 213 Hz body. Try 06 for
the strongest split, or 03 for a shorter hit.
07-12   Hollow Meteor
Two plate modes at ratios 1 and 2.76 feed a short reflection. A second
path hits the 347 Hz body directly. Try 10 for negative feedback.
13-18   Chitin Drum
The first membrane drives the second through a nonlinear bridge.
The 151 Hz shell also receives part of the initial noise. Try 17.

All three models have two brief exciters, three combs, a bridge,
six operator envelopes, a user matrix and 12 internal Virtual Patches.
Native scenes bake in the slider values. The Virtual Patches use
velocity, the mod wheel and slow LFOs for continuing motion.
CC23 becomes a velocity pitch offset instead of an EG3 transient.
The exciters use pink, blue and white noise respectively. The other
five engines remain MIDI-only.

For another bank use a new folder:
python opsix_pm_generator.py --bank "New Atlas" --seed 123 --wildness 0.9

Protocol notes
The sender discovers _korg-synth._tcp.local. only over the opsix USB
adapter. It checks the product identity before exchanging a native
Performance via ObjectService on TCP 50000. RPCs use ZeroMQ DEALER,
a blank delimiter, a little-endian 64-bit transaction ID, a protobuf
rpcz header and a payload. The edit object is |Current Performance|Object.
WriteToBuffer reads the device into memory. ReadFromBuffer loads that
memory into the device. The .op6program wrapper is not sent to the
edit object. The saved library API uses a different Performance wrapper.
No installer, Korg application or Korg service runs on the PC for this.
Transport research
https://github.com/peterswimm/korg-cm3-research
https://github.com/jonnosan/jtx-undocumented-midi-details/tree/main/opsix

Format references
Ian Dixon, Free Opsix Sound Pack, including Virtual 12 String
https://thedigitallifestyle.com/w/download/free-opsix-sound-pack/
OscillatorSink, OpsixAliens
https://github.com/oscillatorsink/synth-patches/tree/master/OpsixAliens
Korg Sound Librarian
https://www.korg.com/us/support/download/software/0/874/4703/
