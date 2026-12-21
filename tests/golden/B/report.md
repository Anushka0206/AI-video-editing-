# Edit report

## The source

- Size: 476x848, 27.8333 s, 30.0 fps. low quality source (476 px wide): ask for the original; zoom limited to 112%.
- Shape: zoom only, no crop.
- Loudness: -15.4 LUFS; to reach -14 LUFS the volume changes by 1.4 dB. Loudness range 2.4 LU (even speaker: the edit gets more visual events).
- Background noise: -51.0 dB in the pauses, so no denoise is needed.
- Cuts already in the clip: 2 at 11.3 s, 12.4 s. Transitions and framing changes go there; no zoom moves across them.
- People: 2 (YuNet + SFace face embeddings, clothes colour as a second signal). 0.0-11.3 s: person A, 11.3-12.4 s: person B, 12.4-27.833 s: person A.
- Podcast / interview style: yes (object near the chin: yes, several people: yes).
- Burned-in text or watermark: yes (found with OpenCV text-like blobs + tesseract).
  - text that stays in one place was found in the picture: it may be a watermark or someone else's handle. Check that you own the clip, keep captions and your own handle off that area.
  - no captions or pop-ins at [0.7573, 0.2854, 0.9198, 0.3029] from 0.0 to 11.3 s (found in this shot)
  - no captions or pop-ins at [0.7573, 0.2854, 0.9198, 0.3029] from 12.4 to 27.8333 s (found in this shot)
  - no captions or pop-ins at [0.0, 0.62, 0.28, 1.0] from 11.3 to 12.4 s (corner zone: a short shot from another camera, nothing could be checked)
  - no captions or pop-ins at [0.72, 0.62, 1.0, 1.0] from 11.3 to 12.4 s (corner zone: a short shot from another camera, nothing could be checked)
  - no captions or pop-ins at [0.72, 0.0, 1.0, 0.2] from 11.3 to 12.4 s (corner zone: a short shot from another camera, nothing could be checked)

## Faces, shot by shot

- 0.0-11.3 s: headroom 0.1762, room for 1 line(s) of text behind the person, something next to the chin at [0.4496, 0.4045, 0.7038, 0.5483].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits next to the chin: captions start below it and no pop-in goes over it
- 11.3-12.4 s: headroom 0.1957, room for 2 line(s) of text behind the person, something next to the chin at [0.3803, 0.388, 0.5378, 0.4741].
  - an object sits next to the chin: captions start below it and no pop-in goes over it
- 12.4-27.833 s: headroom 0.1758, room for 1 line(s) of text behind the person, something next to the chin at [0.4496, 0.4057, 0.7038, 0.5531].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits next to the chin: captions start below it and no pop-in goes over it

## Warnings

- low quality source (476 px wide): ask for the original; zoom limited to 112%
- text that stays in one place was found in the picture: it may be a watermark or someone else's handle. Check that you own the clip, keep captions and your own handle off that area.
- source is below the target width: --upscale needs realesrgan-ncnn-vulkan

## What the talk is about

- Topic: facing discomfort to make a change (niche: motivation, mood: serious-inspiring). Tagged by: mock.
- Beats: hook (0.0-6.5 s); problem (6.7-10.3 s); solution (10.4-15.3 s); reason (15.6-18.9 s); proof (19.3-27.8 s).
- Key point (the one thing to remember): "The pain of changing has to be stronger than the pain of changing."
- 0.0-6.5 s, instruction, energy 3, serious; tagged: guy (keyword), action (action), immediately. (punch); headline: Take action immediately
- 6.7-9.8 s, statement, energy 3, negative; tagged: comments (keyword), don't (negative); picture: comments on a phone saying they do not feel good in their body (quote)
- 9.9-10.3 s, statement, energy 3, negative; tagged: don't (negative)
- 10.4-13.2 s, question, energy 3, curious; tagged: what's (question_word), motivated? (keyword); headline: What's the first step?
- 13.3-15.3 s, instruction, energy 4, serious; tagged: mirror (keyword), uncomfortable. (punch); headline: Look in the mirror; picture: a mirror (icon)
- 15.6-18.9 s, statement, energy 4, inspiring; tagged: uncomfortable, (keyword), change. (punch); headline: That's when you change
- 19.3-21.1 s, statement, energy 2, neutral; tagged: wellness (keyword)
- 21.2-22.3 s, statement, energy 2, neutral; tagged: Michael. (name)
- 23.4-27.8 s, comparison, energy 5, inspiring; tagged: pain (negative), stronger (punch), pain (negative); headline: The pain of changing; picture: two scales weighing the pain of changing against the pain of staying the same (comparison)
