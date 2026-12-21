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
  - no captions or pop-ins at [0.7573, 0.2854, 0.9198, 0.3029] from 11.3 to 12.4 s (inherited from other shots (this shot was too short to check))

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
