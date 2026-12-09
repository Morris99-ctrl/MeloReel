# Music Studio

## What it is

Music Studio is a separate audio workstation inside MeloReel. It provides four built-in synthesizer patches and a local-file audition path. Both sources pass through the same Web Audio processing chain:

1. Bass shelf EQ at 100 Hz.
2. Peaking midrange EQ at 1 kHz.
3. Treble shelf EQ at 10 kHz.
4. Dynamics compression for additional output headroom.
5. Master gain and stereo output analysis.

The three EQ bands are adjustable from −12 dB to +12 dB in 0.5 dB increments. The rotary controls support pointer drag, wheel and keyboard operation. The progress control supports pointer seeking and keyboard seeking. Stereo meters show RMS levels in dBFS.

## Playback scheduler and lifecycle

Synth events are scheduled against the Web Audio clock by a dedicated lookahead scheduler. The visual animation loop only updates the platter, progress display and meters; it does not create musical events. The scheduler schedules a short window of events ahead of the AudioContext clock to reduce timing jitter when the UI is busy. The Studio pauses when its page is hidden or the user navigates to another workspace.

The browser AudioContext is created only after a user starts playback. Pause suspends the context, and shutdown closes it. Local audio is loaded through the browser file picker and a temporary object URL. The previous object URL is revoked when another file is selected, and the current URL is released when the page shuts down.

## Relationship to the Music library

Studio audio is deliberately separate from the Qt Multimedia library player:

- Studio EQ changes only the Studio Web Audio graph.
- Studio files are auditioned temporarily and are not imported into the Music library.
- Studio playback does not change the persistent Music queue or resume checkpoint.
- Studio auditions are not added to listening analytics.
- Starting Studio pauses actively playing Music and Cinema audio.
- Starting Music or Cinema pauses Studio audio.
- Navigating away from Studio pauses the Studio transport.

The Music library continues to use PlaybackController, Qt Multimedia, queue persistence and the existing listening tracker. This separation avoids routing decoded media through an extra browser audio pipeline or implying that the Studio EQ modifies library playback.

## Privacy and packaging

All Studio HTML, CSS and JavaScript are bundled locally. The page does not load remote scripts, styles, images or services. Its Content Security Policy allows blob: only for media playback; the bridge exposes only validated workspace navigation and audio-focus notifications. JavaScript receives no database connection, absolute library paths or general-purpose filesystem methods.

The file picker is controlled by Qt WebEngine and the browser. Selected files are not copied or altered by MeloReel. Studio assets are included in the normal Windows installer and portable ZIP checks.
