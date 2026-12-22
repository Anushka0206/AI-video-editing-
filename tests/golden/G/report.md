# Edit report

## Summary

### Direction

- Theme **warm_amber_on_slate**: warm_amber_on_slate: its accent (hue 39°) is 179° away from the nearest colour of the video (wall and furniture 218°, wall and furniture 220°); pool = podcast themes. Motion personality: snappy.
- Podcast / interview style: yes; people: 1.

### What was made

- Cuts made: 0, seconds saved: 0 (pause trimming off).
- Caption groups: 0
- Zoom moves: 6
- Shakes: 0
- Blurred backgrounds: 0
- Cutouts: 0
- Headlines: 0
- Cutaway scenes: 0
- Pop-ins: 0

### Warnings

- low quality source (476 px wide): ask for the original; zoom limited to 112%
- source is below the target width: --upscale needs realesrgan-ncnn-vulkan
- objects at the face were found with the dark-blob fallback: install ultralytics and run python fetch_model.py yoloworld for the real detector
- face models are not downloaded (python fetch_model.py yunet sface): people could not be told apart
- Captions need a transcript - upload an .srt or type the text.

## The source

- Size: 476x848, 27.8333 s, 30.0 fps. low quality source (476 px wide): ask for the original; zoom limited to 112%.
- Shape: zoom only, no crop.
- Loudness: -15.4 LUFS; to reach -14 LUFS the volume changes by 1.4 dB. Loudness range 2.4 LU (even speaker: the edit gets more visual events).
- Background noise: -51.0 dB in the pauses, so no denoise is needed.
- Cuts already in the clip: 2 at 11.3 s, 12.4 s. Transitions and framing changes go there; no zoom moves across them.
- People: 1 (most faces seen in one shot (face models not downloaded: python fetch_model.py yunet sface; cannot tell people apart across shots)).
- Podcast / interview style: yes (object at the face: yes, several people: no).
- Cameras: 2 (background colour histogram + SSIM with the person masked out (face and body boxes, no mask model)). 0.0-11.3 s: camera A, 11.3-12.4 s: camera B, 12.4-27.833 s: camera A.
- Burned-in text or watermark: no (found with not checked: watermark and text detection is postponed to group K).

## Faces, shot by shot

- 0.0-11.3 s: headroom 0.1762, room for 1 line(s) of text behind the person, dark object next to the face at [0.4496, 0.4045, 0.7038, 0.5483].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits at the face (dark object): captions start below it and no pop-in goes over it
- 11.3-12.4 s: headroom 0.1957, room for 2 line(s) of text behind the person, dark object next to the face at [0.3803, 0.388, 0.5378, 0.4741].
  - an object sits at the face (dark object): captions start below it and no pop-in goes over it
- 12.4-27.833 s: headroom 0.1758, room for 1 line(s) of text behind the person, dark object next to the face at [0.4496, 0.4057, 0.7038, 0.5531].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits at the face (dark object): captions start below it and no pop-in goes over it

## Warnings

- low quality source (476 px wide): ask for the original; zoom limited to 112%
- source is below the target width: --upscale needs realesrgan-ncnn-vulkan
- objects at the face were found with the dark-blob fallback: install ultralytics and run python fetch_model.py yoloworld for the real detector
- face models are not downloaded (python fetch_model.py yunet sface): people could not be told apart

## Edit from the sound alone

- **Captions need a transcript - upload an .srt or type the text.**
- 7 phrases found by loudness (a pause of 0.3 s or more ends a phrase); the first is the hook, the loudest is the key point, the last gets the ending move.
- Made: camera moves from phrase energy. Not made: captions, pop-ins, word colours, headlines, cutouts with text.
  - phrase 0: 0.2-1.2 s, -16.3709 dB, energy 4
  - phrase 1: 1.6-8.3 s, -22.3464 dB, energy 2
  - phrase 2: 8.6-15.4 s, -20.0279 dB, energy 3
  - phrase 3: 15.7-19.0 s, -19.9416 dB, energy 3
  - phrase 4: 19.4-23.0 s, -19.8667 dB, energy 3
  - phrase 5: 23.5-25.8 s, -18.4609 dB, energy 3
  - phrase 6: 26.3-27.8 s, -22.1106 dB, energy 2

## Camera: zoom, blur, cutouts

- Motion personality: **snappy** (drawn with the seed); 6 zoom moves, 0 shake, 0 blur, 0 cutout.
  - zoom 0.2-0.4 s: key_point 1.0 -> 1.12 (power3.out): the key point: close, held for the whole sentence
  - zoom 0.4-11.3 s: feel_push 1.12 -> 1.12 (none): a long stretch with nothing else happening: slow push-in
  - zoom 11.3-11.3 s: cut 1.12 -> 1.12 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 12.4-12.4 s: cut 1.0 -> 1.0 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 12.4-26.3 s: feel_push 1.0 -> 1.034 (none): a long stretch with nothing else happening: slow push-in
  - zoom 26.3-26.8 s: calm 1.034 -> 1.0 (power2.inOut): a calm sentence or a list: wide
