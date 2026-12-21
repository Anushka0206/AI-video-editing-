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
- 32 caption groups; places: 32 lower third; contrast fixes: 8 x box, 20 x shadow_stroke, 4 x pill (0 groups needed none).
  - caption 0 "And if you're a guy" (0.0-0.7 s): contrast 1.3183 -> 6.223 with box (tried: shadow_stroke 4.1518, box 6.223); background luminance 0.2237 ± 0.1909
  - caption 1 "who's like," (0.7-1.3 s): contrast 2.885 -> 8.324 with shadow_stroke (tried: shadow_stroke 8.324); background luminance 0.1573 ± 0.1566
  - caption 2 "I don't feel comfortable with" (1.3-2.9 s): contrast 2.4025 -> 7.4098 with shadow_stroke (tried: shadow_stroke 7.4098); background luminance 0.2021 ± 0.1849
  - caption 3 "where I'm at," (2.9-3.6 s): contrast 2.5048 -> 7.613 with shadow_stroke (tried: shadow_stroke 7.613); background luminance 0.1921 ± 0.177
  - caption 4 "then the only place to" (3.6-4.9 s): contrast 2.2584 -> 7.1143 with shadow_stroke (tried: shadow_stroke 7.1143); background luminance 0.2253 ± 0.1897
  - caption 5 "go is to take action" (4.9-5.9 s): contrast 1.3162 -> 6.219 with box (tried: shadow_stroke 4.1474, box 6.219); background luminance 0.2266 ± 0.1887
  - caption 6 "immediately." (5.9-6.7 s): contrast 2.3928 -> 7.3902 with shadow_stroke (tried: shadow_stroke 7.3902); background luminance 0.2023 ± 0.1865
  - caption 7 "I get comments all the" (6.7-7.7 s): contrast 1.3701 -> 6.3201 with box (tried: shadow_stroke 4.2588, box 6.3201); background luminance 0.2097 ± 0.1873
  - caption 8 "time that are like," (7.7-8.5 s): contrast 2.2692 -> 7.1368 with shadow_stroke (tried: shadow_stroke 7.1368); background luminance 0.2239 ± 0.1888
  - caption 9 "yo," (8.5-8.7 s): contrast 3.5611 -> 9.4425 with shadow_stroke (tried: shadow_stroke 9.4425); background luminance 0.1125 ± 0.1323
  - caption 10 "like," (8.7-8.9 s): contrast 3.5044 -> 9.355 with shadow_stroke (tried: shadow_stroke 9.355); background luminance 0.1147 ± 0.135
  - caption 11 "I don't feel good in" (8.9-9.4 s): contrast 1.3054 -> 10.4503 with pill (tried: shadow_stroke 2.4112, box 3.6126, pill 10.4503); background luminance 0.2259 ± 0.188
  - caption 12 "my body." (9.4-9.9 s): contrast 3.0332 -> 8.5841 with shadow_stroke (tried: shadow_stroke 8.5841); background luminance 0.1456 ± 0.1505
  - caption 13 "I don't feel good." (9.9-10.3 s): contrast 1.3308 -> 10.4503 with pill (tried: shadow_stroke 2.3806, box 3.5845, pill 10.4503); background luminance 0.2304 ± 0.1925
  - caption 14 "Like," (10.3-10.7 s): contrast 3.3585 -> 9.1248 with shadow_stroke (tried: shadow_stroke 9.1248); background luminance 0.1221 ± 0.1406
  - caption 15 "what's the first step to" (10.7-12.2 s): contrast 1.1549 -> 4.5887 with box (tried: shadow_stroke 3.2883, box 4.5887); background luminance 0.1512 ± 0.1504
  - caption 16 "do about getting motivated?" (12.2-13.3 s): contrast 1.4658 -> 6.4897 with box (tried: shadow_stroke 4.4499, box 6.4897); background luminance 0.1883 ± 0.1795
  - caption 17 "I really tell them," (13.3-13.7 s): contrast 2.2992 -> 7.1991 with shadow_stroke (tried: shadow_stroke 7.1991); background luminance 0.2192 ± 0.1875
  - caption 18 "like," (13.7-13.7 s): contrast 3.2764 -> 8.992 with shadow_stroke (tried: shadow_stroke 8.992); background luminance 0.1245 ± 0.1459
  - caption 19 "look in the mirror until" (13.7-14.6 s): contrast 1.357 -> 6.2958 with box (tried: shadow_stroke 4.2319, box 6.2958); background luminance 0.2166 ± 0.1847
  - caption 20 "you feel uncomfortable." (14.6-15.5 s): contrast 2.6274 -> 7.8495 with shadow_stroke (tried: shadow_stroke 7.8495); background luminance 0.1661 ± 0.1835
  - caption 21 "Because when you feel uncomfortable," (15.5-17.4 s): contrast 1.3966 -> 6.3681 with box (tried: shadow_stroke 4.3124, box 6.3681); background luminance 0.2032 ± 0.1853
  - caption 22 "that's when you're actually going" (17.4-18.3 s): contrast 2.5568 -> 7.7142 with shadow_stroke (tried: shadow_stroke 7.7142); background luminance 0.1792 ± 0.1815
  - caption 23 "to make a change." (18.3-19.1 s): contrast 2.4989 -> 7.6014 with shadow_stroke (tried: shadow_stroke 7.6014); background luminance 0.1893 ± 0.1809
  - caption 24 "I actually think this is" (19.3-20.3 s): contrast 2.2934 -> 7.1872 with shadow_stroke (tried: shadow_stroke 7.1872); background luminance 0.2225 ± 0.1853
  - caption 25 "a higher up wellness quote." (20.3-21.1 s): contrast 1.4304 -> 6.4283 with box (tried: shadow_stroke 4.3801, box 6.4283); background luminance 0.1994 ± 0.1787
  - caption 26 "I'm about to steal a" (21.1-21.7 s): contrast 2.2943 -> 7.1889 with shadow_stroke (tried: shadow_stroke 7.1889); background luminance 0.2204 ± 0.1873
  - caption 27 "shout out," (21.7-22.0 s): contrast 2.8698 -> 8.2968 with shadow_stroke (tried: shadow_stroke 8.2968); background luminance 0.1588 ± 0.1571
  - caption 28 "Michael." (22.0-22.5 s): contrast 3.0761 -> 8.6577 with shadow_stroke (tried: shadow_stroke 8.6577); background luminance 0.1415 ± 0.1498
  - caption 29 "The pain of changing has" (23.4-25.2 s): contrast 1.2378 -> 10.4503 with pill (tried: shadow_stroke 2.4972, box 3.6903, pill 10.4503); background luminance 0.2065 ± 0.1833
  - caption 30 "to be stronger than the" (25.2-27.3 s): contrast 2.5436 -> 7.6886 with shadow_stroke (tried: shadow_stroke 7.6886); background luminance 0.1771 ± 0.1857
  - caption 31 "pain of changing." (27.3-28.0 s): contrast 1.3619 -> 10.4503 with pill (tried: shadow_stroke 2.3441, box 3.5507, pill 10.4503); background luminance 0.2364 ± 0.1975
