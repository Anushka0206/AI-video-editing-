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

- Theme: **warm_amber_on_slate** - warm_amber_on_slate: its accent (hue 39°) is 176° away from the nearest colour of the video (wall and furniture 220°, wall and furniture 215°, wall and furniture 219°); pool = the direction's themes.
- Colours of the video (hue in degrees; no hue = white, grey or black, not used): wall and furniture 220° (43%); wall and furniture 215° (33%); wall and furniture 219° (24%); wall and furniture no hue (0%); clothes no hue (79%); clothes no hue (21%).
- Themes by distance from those colours: warm_amber_on_slate 176°, cream_and_black 148°.
- 28 caption groups; places: 17 moved to a free place, 11 lower third; contrast fixes: 21 x shadow_stroke, 5 x box, 2 x pill (0 groups needed none).
  - caption 0 "where I'm at," (2.9-3.6 s): contrast 2.3139 -> 7.2295 with shadow_stroke (tried: shadow_stroke 7.2295); background luminance 0.3074 ± 0.0964
  - caption 1 "then the only place to" (3.6-4.9 s): contrast 2.4055 -> 7.4159 with shadow_stroke (tried: shadow_stroke 7.4159); background luminance 0.2633 ± 0.1232
  - caption 2 "go is to take action" (4.9-5.9 s): contrast 1.3548 -> 6.2917 with box (tried: shadow_stroke 4.2274, box 6.2917); background luminance 0.2803 ± 0.1217
  - caption 3 "immediately." (5.9-6.7 s): contrast 2.2946 -> 7.1897 with shadow_stroke (tried: shadow_stroke 7.1897); background luminance 0.26 ± 0.1475
  - caption 4 "I get comments all the" (6.7-7.7 s): contrast 1.3308 -> 6.2468 with box (tried: shadow_stroke 4.1779, box 6.2468); background luminance 0.2752 ± 0.135
  - caption 5 "time that are like," (7.7-8.5 s): contrast 2.3763 -> 7.3569 with shadow_stroke (tried: shadow_stroke 7.3569); background luminance 0.2844 ± 0.1074
  - caption 6 "yo," (8.5-8.7 s): contrast 2.5054 -> 7.6141 with shadow_stroke (tried: shadow_stroke 7.6141); background luminance 0.2948 ± 0.0743
  - caption 7 "like," (8.7-8.9 s): contrast 2.4148 -> 7.4345 with shadow_stroke (tried: shadow_stroke 7.4345); background luminance 0.304 ± 0.0809
  - caption 8 "I don't feel good in" (8.9-9.4 s): contrast 1.2508 -> 10.4503 with pill (tried: shadow_stroke 2.4801, box 3.675, pill 10.4503); background luminance 0.2859 ± 0.1085
  - caption 9 "my body." (9.4-9.9 s): contrast 2.403 -> 7.4109 with shadow_stroke (tried: shadow_stroke 7.4109); background luminance 0.3047 ± 0.0822
  - caption 10 "I don't feel good." (9.9-10.3 s): contrast 1.2387 -> 10.4503 with pill (tried: shadow_stroke 2.4959, box 3.6892, pill 10.4503); background luminance 0.2829 ± 0.1072
  - caption 11 "Like," (10.3-10.7 s): contrast 2.5269 -> 7.6561 with shadow_stroke (tried: shadow_stroke 7.6561); background luminance 0.2902 ± 0.0753
  - caption 12 "what's the first step to" (10.7-12.2 s): contrast 1.2511 -> 4.72 with box (tried: shadow_stroke 3.4514, box 4.72); background luminance 0.1463 ± 0.1283
  - caption 13 "do about getting motivated?" (12.2-13.3 s): contrast 1.454 -> 6.4694 with box (tried: shadow_stroke 4.4268, box 6.4694); background luminance 0.1889 ± 0.1823
  - caption 14 "I really tell them," (13.3-13.7 s): contrast 2.2992 -> 7.1991 with shadow_stroke (tried: shadow_stroke 7.1991); background luminance 0.2192 ± 0.1875
  - caption 15 "like," (13.7-13.7 s): contrast 3.2764 -> 8.992 with shadow_stroke (tried: shadow_stroke 8.992); background luminance 0.1245 ± 0.1459
  - caption 16 "look in the mirror until" (13.7-14.6 s): contrast 1.357 -> 6.2958 with box (tried: shadow_stroke 4.2319, box 6.2958); background luminance 0.2166 ± 0.1847
  - caption 17 "you feel uncomfortable." (14.6-15.5 s): contrast 2.9298 -> 8.4035 with shadow_stroke (tried: shadow_stroke 8.4035); background luminance 0.1318 ± 0.1765
  - caption 18 "Because when you feel uncomfortable," (15.5-17.4 s): contrast 1.7484 -> 4.9709 with shadow_stroke (tried: shadow_stroke 4.9709); background luminance 0.1303 ± 0.1699
  - caption 19 "that's when you're actually going" (17.4-18.3 s): contrast 2.5568 -> 7.7142 with shadow_stroke (tried: shadow_stroke 7.7142); background luminance 0.1792 ± 0.1815
  - caption 20 "to make a change." (18.3-19.1 s): contrast 2.7142 -> 8.0127 with shadow_stroke (tried: shadow_stroke 8.0127); background luminance 0.1569 ± 0.1799
  - caption 21 "I actually think this is" (19.3-20.3 s): contrast 2.4946 -> 7.593 with shadow_stroke (tried: shadow_stroke 7.593); background luminance 0.195 ± 0.176
  - caption 22 "a higher up wellness quote." (20.3-21.1 s): contrast 2.4333 -> 7.4715 with shadow_stroke (tried: shadow_stroke 7.4715); background luminance 0.2073 ± 0.1742
  - caption 23 "I'm about to steal a" (21.1-21.7 s): contrast 2.2571 -> 7.1116 with shadow_stroke (tried: shadow_stroke 7.1116); background luminance 0.2421 ± 0.1731
  - caption 24 "shout out," (21.7-22.0 s): contrast 2.5199 -> 7.6425 with shadow_stroke (tried: shadow_stroke 7.6425); background luminance 0.2089 ± 0.1578
  - caption 25 "Michael." (22.0-22.5 s): contrast 2.5739 -> 7.7473 with shadow_stroke (tried: shadow_stroke 7.7473); background luminance 0.2011 ± 0.1569
  - caption 26 "The pain of changing has" (23.4-23.4 s): contrast 2.4822 -> 7.5685 with shadow_stroke (tried: shadow_stroke 7.5685); background luminance 0.2264 ± 0.1467
  - caption 27 "pain of changing." (27.3-28.0 s): contrast 2.2923 -> 7.1848 with shadow_stroke (tried: shadow_stroke 7.1848); background luminance 0.3016 ± 0.1065
- caption group 0 (And...) not shown: a headline is on screen
- caption group 1 (who's...) not shown: a headline is on screen
- caption group 2 (I...) not shown: a headline is on screen
- caption group 30 (to...) not shown: a headline is on screen

## Camera: zoom, blur, cutouts

- Motion personality: **smooth** (drawn with the seed); 12 zoom moves, 0 shake, 2 blur, 1 cutout.
  - zoom 0.0-2.9 s: feel_push 1.072 -> 1.12 (none): nothing changed for 2.9 s (energy 3 allows 2.1 s) and no zoom change fits: a slow push
  - zoom 0.0-5.9 s: feel_push 1.12 -> 1.1639 (none): a long stretch with nothing else happening: slow push-in
  - zoom 5.9-6.1 s: punch_in 1.1639 -> 1.12 (power2.inOut): a punch word: punch-in on the word
  - zoom 7.1-7.6 s: punch_out 1.12 -> 1.114 (power2.inOut): after the punch line: ease back
  - zoom 11.3-11.3 s: cut 1.114 -> 1.0 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 11.3-12.4 s: reaction 1.0 -> 1.08 (none): a reaction shot is kept and slowly zoomed in
  - zoom 12.4-12.4 s: cut 1.08 -> 1.0 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 14.9-15.0 s: punch_in 1.0 -> 1.12 (power2.inOut): a punch word: punch-in on the word
  - zoom 15.9-16.4 s: punch_out 1.12 -> 1.0 (power2.inOut): after the punch line: ease back
  - zoom 18.6-18.8 s: punch_in 1.0 -> 1.12 (power2.inOut): a punch word: punch-in on the word
  - zoom 19.6-20.1 s: punch_out 1.12 -> 1.0 (power2.inOut): after the punch line: ease back
  - zoom 20.1-27.8 s: feel_push 1.0 -> 1.0476 (none): a long stretch with nothing else happening: slow push-in
  - blur 0.0-2.6 s: 28 px: hook: headline over a blurred background (no room behind the person)
  - headline 0.0-2.6 s: "take action immediately" (no room behind the person: headline over a blurred background)
  - blur 21.2-22.3 s: 20 px: energy is rising before the key point: the background blurs 0 to rising_px
  - cutout 23.4-25.4 s: cutout_on_bg (key_point) headline "The pain of changing"
- headline at 23.4 s is squeezed: little room above the head

## Graphics: cutaways, pop-ins, transitions

- 1 cutaway scene(s) (12% of the time), 0 pop-in(s), 2 transition(s).
  - scene 6.6-9.9 s: phone_quote in a phone (decor: glow; motion fade_rise) - sentence 1 is quote: phone_quote cutaway (phone) - items: I get comments all the time that are like | yo like | I don't feel good in my body
  - transition 6.6-6.9 s: blur_dissolve (face_to_scene, 10 frames)
  - transition 9.6-9.9 s: zoom_through (scene_to_face, 8 frames)
- left out: sentence 8 (compare_split): this is the key point; only a number_fact may cut away here
- left out: pop-in "mirror": no icon in the library fits "mirror"
- left out: pop-in "Michael": a scene, cutout or headline is on screen

## Pacing, hook, ending

- Pause trimming: off (--trim-pauses switches it on).
- Hook checklist (first 3 s):
  - frame 0: face visible and already zoomed to medium: pass
  - a caption or headline by 0.3 s: pass
  - one strong element within 1.5 s: pass
  - a transition or framing change by 3 s: pass
- Pacing: 2 stretch(es) were longer than their energy allows; 1 fixed; 0.0-2.9 s slow_push.
- 0 optional event(s) dropped just before the key point.
- Loudness rules: nothing to add.
- Ending: 0.0003 s after the last word (too short); captions in the ending keep only the CTA verb as emphasis.
- Reaction shots (the other person between two shots of the same person): 11.3-12.4 s.
- loudness range 2.4 LU is below 4: a calm, even speaker, so the pacing gaps are 0.85 times shorter
- 1 stretch(es) are longer than the pacing rule allows and could not be fixed (a blurred background with a headline, or a pop-in, needs a headline or an object there): 23.4-27.3 s
- ending: only 0.00 s after the last word (the rule is 0.5 s): a loop will not be clean; --trim-pauses keeps it

## Look (direction)

- Direction: **editorial_podcast**, motion personality smooth, caption entry slide_up, theme warm_amber_on_slate, seed 1.
- Directions by score: editorial_podcast (chosen by the user).
- Similarity to the recent runs of this video: 0.11 (reshuffled above the limit).
