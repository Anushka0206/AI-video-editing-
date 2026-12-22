# Edit report

## The source

- Size: 476x848, 27.8333 s, 30.0 fps. low quality source (476 px wide): ask for the original; zoom limited to 112%.
- Shape: zoom only, no crop.
- Loudness: -15.4 LUFS; to reach -14 LUFS the volume changes by 1.4 dB. Loudness range 2.4 LU (even speaker: the edit gets more visual events).
- Background noise: -51.0 dB in the pauses, so no denoise is needed.
- Cuts already in the clip: 2 at 11.3 s, 12.4 s. Transitions and framing changes go there; no zoom moves across them.
- People: 2 (YuNet + SFace face embeddings, clothes colour as a second signal). 0.0-11.3 s: person A, 11.3-12.4 s: person B, 12.4-27.833 s: person A.
- Podcast / interview style: yes (object at the face: yes, several people: yes).
- Cameras: 2 (background colour histogram + SSIM with the person masked out (person mask model: modnet)). 0.0-11.3 s: camera A, 11.3-12.4 s: camera B, 12.4-27.833 s: camera A.
- Burned-in text or watermark: no (found with not checked: watermark and text detection is postponed to group K).

## Faces, shot by shot

- 0.0-11.3 s: headroom 0.1762, room for 1 line(s) of text behind the person, microphone next to the face at [0.4477, 0.4018, 0.7783, 0.5925], hand next to the face at [0.0085, 0.5085, 0.2287, 0.5922].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits at the face (hand, microphone): captions start below it and no pop-in goes over it
- 11.3-12.4 s: headroom 0.1957, room for 2 line(s) of text behind the person, microphone next to the face at [0.2183, 0.3805, 0.5423, 0.522].
  - an object sits at the face (microphone): captions start below it and no pop-in goes over it
- 12.4-27.833 s: headroom 0.1758, room for 1 line(s) of text behind the person, microphone next to the face at [0.4476, 0.4022, 0.7782, 0.5928].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits at the face (microphone): captions start below it and no pop-in goes over it

## Warnings

- low quality source (476 px wide): ask for the original; zoom limited to 112%
- source is below the target width: --upscale needs realesrgan-ncnn-vulkan

## What the talk is about

- Topic: facing discomfort to make a change (niche: motivation, mood: serious-inspiring). Tagged by: mock.
- Beats: hook (0.0-6.5 s); problem (6.7-10.3 s); solution (10.4-15.3 s); reason (15.6-18.9 s); proof (19.3-27.8 s).
- Key point (the one thing to remember): "The pain of changing has to be stronger than the pain of changing."
- 0.0-6.5 s, instruction, energy 3, serious; tagged: guy (keyword), action (action), immediately. (punch); punch word: immediately.; headline: take action immediately
- 6.7-9.8 s, statement, energy 3, negative; tagged: comments (keyword), don't (negative); picture: comments on a phone saying they do not feel good in their body (quote)
- 9.9-10.3 s, statement, energy 3, negative; tagged: don't (negative)
- 10.4-13.2 s, question, energy 3, curious; tagged: what's (question_word), motivated? (keyword); headline: what's the first step
- 13.3-15.3 s, instruction, energy 4, serious; tagged: mirror (keyword), uncomfortable. (punch); punch word: uncomfortable.; headline: look in the mirror; picture: a mirror (icon)
- 15.6-18.9 s, statement, energy 4, inspiring; tagged: uncomfortable, (keyword), change. (punch); punch word: change.; headline: that's when you're … change
- 19.3-21.1 s, statement, energy 2, neutral; tagged: wellness (keyword)
- 21.2-22.3 s, statement, energy 2, neutral; tagged: Michael. (name)
- 23.4-27.8 s, comparison, energy 5, inspiring; tagged: pain (negative), stronger (punch), pain (negative); punch word: stronger; headline: The pain of changing; picture: two scales weighing the pain of changing against the pain of staying the same (comparison)

## Theme and captions

- Theme: **warm_amber_on_slate** - warm_amber_on_slate: its accent (hue 39°) is 176° away from the nearest colour of the video (wall and furniture 220°, wall and furniture 215°, wall and furniture 219°); pool = podcast themes.
- Colours of the video (hue in degrees; no hue = white, grey or black, not used): wall and furniture 220° (43%); wall and furniture 215° (33%); wall and furniture 219° (24%); wall and furniture no hue (0%); clothes no hue (79%); clothes no hue (21%).
- Themes by distance from those colours: warm_amber_on_slate 176°, cream_and_black 148°.
- 28 caption groups; places: 19 lower third, 9 moved to a free place; contrast fixes: 19 x shadow_stroke, 4 x box, 5 x pill (0 groups needed none).
  - caption 0 "where I'm at," (2.9-3.6 s): contrast 2.2998 -> 7.2003 with shadow_stroke (tried: shadow_stroke 7.2003); background luminance 0.2673 ± 0.1392
  - caption 1 "then the only place to" (3.6-4.9 s): contrast 2.2292 -> 7.0531 with shadow_stroke (tried: shadow_stroke 7.0531); background luminance 0.2741 ± 0.1469
  - caption 2 "go is to take action" (4.9-5.9 s): contrast 1.3444 -> 6.2723 with box (tried: shadow_stroke 4.206, box 6.2723); background luminance 0.2792 ± 0.1263
  - caption 3 "immediately." (5.9-6.7 s): contrast 2.3582 -> 7.3202 with shadow_stroke (tried: shadow_stroke 7.3202); background luminance 0.2302 ± 0.1651
  - caption 4 "I get comments all the" (6.7-7.7 s): contrast 1.3443 -> 6.2721 with box (tried: shadow_stroke 4.2057, box 6.2721); background luminance 0.2371 ± 0.1685
  - caption 5 "time that are like," (7.7-8.5 s): contrast 2.3907 -> 7.3861 with shadow_stroke (tried: shadow_stroke 7.3861); background luminance 0.2792 ± 0.11
  - caption 6 "yo," (8.5-8.7 s): contrast 2.4718 -> 7.548 with shadow_stroke (tried: shadow_stroke 7.548); background luminance 0.2709 ± 0.1038
  - caption 7 "like," (8.7-8.9 s): contrast 2.3616 -> 7.327 with shadow_stroke (tried: shadow_stroke 7.327); background luminance 0.2909 ± 0.1037
  - caption 8 "I don't feel good in" (8.9-9.4 s): contrast 1.2798 -> 10.4503 with pill (tried: shadow_stroke 2.443, box 3.6416, pill 10.4503); background luminance 0.2864 ± 0.1183
  - caption 9 "my body." (9.4-9.9 s): contrast 2.3888 -> 7.3822 with shadow_stroke (tried: shadow_stroke 7.3822); background luminance 0.2981 ± 0.0914
  - caption 10 "I don't feel good." (9.9-10.3 s): contrast 1.2413 -> 10.4503 with pill (tried: shadow_stroke 2.4925, box 3.6862, pill 10.4503); background luminance 0.2848 ± 0.1062
  - caption 11 "Like," (10.3-10.7 s): contrast 2.499 -> 7.6017 with shadow_stroke (tried: shadow_stroke 7.6017); background luminance 0.2372 ± 0.133
  - caption 12 "what's the first step to" (10.7-12.2 s): contrast 1.0606 -> 10.4503 with pill (tried: shadow_stroke 3.1191, box 4.4481, pill 10.4503); background luminance 0.182 ± 0.1509
  - caption 13 "do about getting motivated?" (12.2-13.3 s): contrast 2.0289 -> 5.433 with shadow_stroke (tried: shadow_stroke 5.433); background luminance 0.0888 ± 0.163
  - caption 14 "I really tell them," (13.3-13.7 s): contrast 2.2992 -> 7.1991 with shadow_stroke (tried: shadow_stroke 7.1991); background luminance 0.2192 ± 0.1875
  - caption 15 "like," (13.7-13.7 s): contrast 3.2764 -> 8.992 with shadow_stroke (tried: shadow_stroke 8.992); background luminance 0.1245 ± 0.1459
  - caption 16 "look in the mirror until" (13.7-14.6 s): contrast 1.357 -> 6.2958 with box (tried: shadow_stroke 4.2319, box 6.2958); background luminance 0.2166 ± 0.1847
  - caption 17 "you feel uncomfortable." (14.6-15.5 s): contrast 2.9298 -> 8.4035 with shadow_stroke (tried: shadow_stroke 8.4035); background luminance 0.1318 ± 0.1765
  - caption 18 "Because when you feel uncomfortable," (15.5-17.4 s): contrast 1.7484 -> 4.9709 with shadow_stroke (tried: shadow_stroke 4.9709); background luminance 0.1303 ± 0.1699
  - caption 19 "that's when you're actually going" (17.4-18.3 s): contrast 2.5568 -> 7.7142 with shadow_stroke (tried: shadow_stroke 7.7142); background luminance 0.1792 ± 0.1815
  - caption 20 "to make a change." (18.3-19.1 s): contrast 2.6387 -> 7.8711 with shadow_stroke (tried: shadow_stroke 7.8711); background luminance 0.1702 ± 0.1777
  - caption 21 "I actually think this is" (19.3-20.3 s): contrast 2.4946 -> 7.593 with shadow_stroke (tried: shadow_stroke 7.593); background luminance 0.195 ± 0.176
  - caption 22 "a higher up wellness quote." (20.3-21.1 s): contrast 1.4214 -> 6.4124 with box (tried: shadow_stroke 4.3621, box 6.4124); background luminance 0.2068 ± 0.174
  - caption 23 "I'm about to steal a" (21.1-21.7 s): contrast 2.2571 -> 7.1116 with shadow_stroke (tried: shadow_stroke 7.1116); background luminance 0.2421 ± 0.1731
  - caption 24 "shout out," (21.7-22.0 s): contrast 2.5199 -> 7.6425 with shadow_stroke (tried: shadow_stroke 7.6425); background luminance 0.2089 ± 0.1578
  - caption 25 "Michael." (22.0-22.5 s): contrast 2.5393 -> 7.6804 with shadow_stroke (tried: shadow_stroke 7.6804); background luminance 0.206 ± 0.1575
  - caption 26 "The pain of changing has" (23.4-23.4 s): contrast 1.1867 -> 10.4503 with pill (tried: shadow_stroke 2.5664, box 3.7517, pill 10.4503); background luminance 0.2248 ± 0.1469
  - caption 27 "pain of changing." (27.3-28.0 s): contrast 1.294 -> 10.4503 with pill (tried: shadow_stroke 2.4253, box 3.6255, pill 10.4503); background luminance 0.3017 ± 0.1081
- caption group 0 (And...) not shown: a headline is on screen
- caption group 1 (who's...) not shown: a headline is on screen
- caption group 2 (I...) not shown: a headline is on screen
- caption group 30 (to...) not shown: a headline is on screen

## Camera: zoom, blur, cutouts

- Motion personality: **snappy** (drawn with the seed); 11 zoom moves, 1 shake, 2 blur, 1 cutout.
  - zoom 0.0-5.9 s: feel_push 1.0 -> 1.0392 (none): a long stretch with nothing else happening: slow push-in
  - zoom 5.9-6.1 s: punch_in 1.0392 -> 1.12 (power3.out): a punch word: punch-in on the word
  - zoom 7.1-7.6 s: punch_out 1.12 -> 1.0392 (power2.inOut): after the punch line: ease back
  - zoom 10.4-10.4 s: beat 1.0392 -> 1.12 (none): a new beat: medium, as a jump cut
  - zoom 11.3-11.3 s: cut 1.12 -> 1.12 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 12.4-12.4 s: cut 1.0 -> 1.0 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 14.9-15.0 s: punch_in 1.0 -> 1.12 (power3.out): a punch word: punch-in on the word
  - zoom 15.9-16.4 s: punch_out 1.12 -> 1.0 (power2.inOut): after the punch line: ease back
  - zoom 18.6-18.8 s: punch_in 1.0 -> 1.12 (power3.out): a punch word: punch-in on the word
  - zoom 19.6-20.1 s: punch_out 1.12 -> 1.0 (power2.inOut): after the punch line: ease back
  - zoom 20.1-27.8 s: feel_push 1.0 -> 1.0476 (none): a long stretch with nothing else happening: slow push-in
  - blur 0.0-2.6 s: 28 px: hook: headline over a blurred background (no room behind the person)
  - headline 0.0-2.6 s: "take action immediately" (no room behind the person: headline over a blurred background)
  - blur 21.2-22.3 s: 20 px: energy is rising before the key point: the background blurs 0 to rising_px
  - cutout 23.4-25.4 s: cutout_on_bg (key_point) headline "The pain of changing"
  - shake 25.8-25.9 s: micro shake on the key-point punch word (snappy)
- headline at 23.4 s is squeezed: little room above the head

## Sound

- Family **sharp** (motion personality snappy); 6 sfx. Music bed: **drive_minor** (92 BPM; mood inspiring+serious, energy 3.22 fits its range, 92 BPM in the mid band 80-110); -22 dB under the voice, -30 dB while words are spoken.
- Key point at frame 703: riser before it, hit on it, the bed drops out just before it.
  - hit at 5.90 s (file starts frame 177, -20 dB): zoom:punch_in at frame 177
  - whoosh at 10.40 s (file starts frame 305, -19 dB): zoom:beat at frame 312
  - hit at 14.87 s (file starts frame 446, -23 dB): zoom:punch_in at frame 446
  - hit at 18.63 s (file starts frame 559, -21 dB): zoom:punch_in at frame 559
  - riser at 23.13 s (file starts frame 670, -24 dB): a riser that ends just before the key point
  - hit at 23.43 s (file starts frame 703, -18 dB): the key point
- dropped hit at frame 703: another sound is within 0.3 s
