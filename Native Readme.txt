COMB ATLAS    /    Live USB edition

1. Extract the entire generator ZIP. On Windows run Start.cmd.
   Requires Python with Dear PyGui. The bundled PyZMQ extension is
   for Windows x64 Python 3.12+ and was tested on Python 3.14.
2. Connect the opsix over USB and select one of the nine physical models.
   No MIDI port selection, Sound Librarian or Bonjour is needed.
3. Live USB starts enabled. Launching connects without sending.
   Move a slider, click New scene, or enable Drift. The first edit
   backs up and replaces the unsaved sound. A model or material change
   also loads a complete program. Other changes update its parameters
   in place. Use WRITE on the synth to keep a sound.

Live USB targets only the edit buffer, even if a slot is selected.
All nine physical models support live USB. Use one generator
window at a time. The worker keeps the newest pending edit, sends
up to 30 updates per second and checks readback during movement and
after you stop. Drift generates up to 20 updates per second. Dragging
a slider stops Drift. Wildness shapes the next random target. Glide
sets transition duration. MIDI performance controls affect notes only.

Switch Live USB off for local editing. Switching it back on loads the
current scene. If verification fails, check the status and toggle Live
USB to reconnect. Panic also disables Live USB. Optional Auto CC (PM)
is for manual MIDI mappings and switches off live USB.

The nine physical models passed edit-buffer tests on an original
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

19-24   Cathedral Seed
A noise burst drives five coupled combs. Raise 3 -> 6 to bypass the bridge.
25-30   Tidal Lung
Pink noise and a saw reed enter a phaser. Try holding Breath pressure up.
31-36   Ion Choir
Two strings meet at a ring modulator. Detune its carrier slowly.
37-42   Fossil Clock
A gated comb and stepped noise feed a decimator before the upper modes.
43-48   Mirror Ice
A delayed reflection feeds the body. Raise 6 -> 4 for a second path.
49-54   Thorn Cello
Sustain the noise bow and push the folded signal through the bridge.

All nine models include six operators, the user matrix and 12 Virtual
Patches. No hardware parameter setup is required. The six new models
have routing sliders below their diagrams. The optional legacy templates
are MIDI-only and require their own mapping. Leave them hidden for USB.

Opening and exporting
Open a Comb Atlas .op6program or Atlas .syx to recall one sound.
With Live USB enabled, opening a patch replaces unsaved edits immediately.
With Live USB off, use Send to opsix when ready. Open accepts programs
matching this generator. Third-party programs and DX7 imports are outside
its editor. For custom native names without a material suffix, the next
random scene uses Frosted wire. Quantized native values recall one
equivalent slider position. Use Atlas .syx to retain exact positions.

Export Atlas .syx stores the whole native program and scene in a private
7D SysEx envelope. Reopen it here. Do not send it with a MIDI utility.
Export DX7 bank .syx creates a standard 4104-byte bank. Voice 1 is an FM
interpretation of the current scene, followed by kept native scenes in
order and variations to fill 32 voices. No combs, user matrix or virtual
patches survive DX7 conversion. The generator never sends a DX7 bank.
Back up your sounds before using a bank importer.
DX7 format reference
https://raw.githubusercontent.com/francoiswnel/DX7Dump/master/sysex-format.txt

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
