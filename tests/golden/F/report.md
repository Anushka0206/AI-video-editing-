# Edit report

## The source

- Size: 476x848, 26.7 s, 30.0 fps. low quality source (476 px wide): ask for the original; zoom limited to 112%.
- Shape: zoom only, no crop.
- Loudness: -15.5 LUFS; to reach -14 LUFS the volume changes by 1.5 dB. Loudness range 2.0 LU (even speaker: the edit gets more visual events).
- Background noise: -49.9 dB in the pauses, so no denoise is needed.
- Cuts already in the clip: 2 at 11.3 s, 12.4 s. Transitions and framing changes go there; no zoom moves across them.
- People: 2 (YuNet + SFace face embeddings, clothes colour as a second signal). 0.0-11.3 s: person A, 11.3-12.4 s: person B, 12.4-26.7 s: person A.
- Podcast / interview style: yes (object at the face: yes, several people: yes).
- Cameras: 2 (background colour histogram + SSIM with the person masked out (person mask model: modnet)). 0.0-11.3 s: camera A, 11.3-12.4 s: camera B, 12.4-26.7 s: camera A.
- Burned-in text or watermark: no (found with not checked: watermark and text detection is postponed to group K).

## Faces, shot by shot

- 0.0-11.3 s: headroom 0.1758, room for 1 line(s) of text behind the person, microphone next to the face at [0.4478, 0.4015, 0.7787, 0.5928].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits at the face (microphone): captions start below it and no pop-in goes over it
- 11.3-12.4 s: headroom 0.196, room for 2 line(s) of text behind the person, microphone next to the face at [0.2166, 0.3805, 0.5422, 0.5188].
  - an object sits at the face (microphone): captions start below it and no pop-in goes over it
- 12.4-26.7 s: headroom 0.1753, room for 1 line(s) of text behind the person, microphone next to the face at [0.4475, 0.4021, 0.7781, 0.5931], hand next to the face at [0.0229, 0.521, 0.2697, 0.6205].
  - low headroom: the zoom centre moves down so the head is never cut off at the top
  - an object sits at the face (hand, microphone): captions start below it and no pop-in goes over it

## Warnings

- low quality source (476 px wide): ask for the original; zoom limited to 112%
- source is below the target width: --upscale needs realesrgan-ncnn-vulkan

## What the talk is about

- Topic: facing discomfort to make a change (niche: motivation, mood: serious-inspiring). Tagged by: mock.
- Beats: hook (0.0-6.5 s); problem (6.7-10.3 s); solution (10.4-15.3 s); reason (15.6-18.9 s); proof (19.1-26.7 s).
- Key point (the one thing to remember): "The pain of changing has to be stronger than the pain of changing."
- 0.0-6.5 s, instruction, energy 3, serious; tagged: guy (keyword), action (action), immediately. (punch); punch word: immediately.; headline: take action immediately
- 6.7-9.8 s, statement, energy 3, negative; tagged: comments (keyword), don't (negative); picture: comments on a phone saying they do not feel good in their body (quote)
- 9.9-10.3 s, statement, energy 3, negative; tagged: don't (negative)
- 10.4-13.2 s, question, energy 3, curious; tagged: what's (question_word), motivated? (keyword); headline: what's the first step
- 13.3-15.3 s, instruction, energy 4, serious; tagged: mirror (keyword), uncomfortable. (punch); punch word: uncomfortable.; headline: look in the mirror; picture: a mirror (icon)
- 15.6-18.9 s, statement, energy 4, inspiring; tagged: uncomfortable, (keyword), change. (punch); punch word: change.; headline: that's when you're … change
- 19.1-20.9 s, statement, energy 2, neutral; tagged: wellness (keyword)
- 21.0-22.0 s, statement, energy 2, neutral; tagged: Michael. (name)
- 22.3-26.7 s, comparison, energy 5, inspiring; tagged: pain (negative), stronger (punch), pain (negative); punch word: stronger; headline: The pain of changing; picture: two scales weighing the pain of changing against the pain of staying the same (comparison)

## Theme and captions

- Theme: **warm_amber_on_slate** - warm_amber_on_slate: its accent (hue 39°) is 175° away from the nearest colour of the video (wall and furniture 220°, wall and furniture 215°, wall and furniture 219°, clothes 224°); pool = podcast themes.
- Colours of the video (hue in degrees; no hue = white, grey or black, not used): wall and furniture 220° (42%); wall and furniture 215° (30%); wall and furniture 219° (27%); wall and furniture no hue (0%); clothes no hue (72%); clothes 224° (28%).
- Themes by distance from those colours: warm_amber_on_slate 175°, cream_and_black 144°.
- 28 caption groups; places: 20 moved to a free place, 8 lower third; contrast fixes: 22 x shadow_stroke, 4 x box, 2 x pill (0 groups needed none).
  - caption 0 "where I'm at," (2.9-3.6 s): contrast 2.3766 -> 7.3575 with shadow_stroke (tried: shadow_stroke 7.3575); background luminance 0.2993 ± 0.0925
  - caption 1 "then the only place to" (3.6-4.9 s): contrast 2.2873 -> 7.1745 with shadow_stroke (tried: shadow_stroke 7.1745); background luminance 0.2752 ± 0.1338
  - caption 2 "go is to take action" (4.9-5.9 s): contrast 1.3082 -> 6.2036 with box (tried: shadow_stroke 4.1306, box 6.2036); background luminance 0.2887 ± 0.1295
  - caption 3 "immediately." (5.9-6.7 s): contrast 2.2879 -> 7.1758 with shadow_stroke (tried: shadow_stroke 7.1758); background luminance 0.2621 ± 0.1468
  - caption 4 "I get comments all the" (6.7-7.7 s): contrast 1.3261 -> 6.2378 with box (tried: shadow_stroke 4.168, box 6.2378); background luminance 0.2764 ± 0.1354
  - caption 5 "time that are like," (7.7-8.5 s): contrast 2.3432 -> 7.2895 with shadow_stroke (tried: shadow_stroke 7.2895); background luminance 0.2886 ± 0.1095
  - caption 6 "yo," (8.5-8.7 s): contrast 2.536 -> 7.6739 with shadow_stroke (tried: shadow_stroke 7.6739); background luminance 0.2915 ± 0.0725
  - caption 7 "like," (8.7-8.9 s): contrast 2.4676 -> 7.5398 with shadow_stroke (tried: shadow_stroke 7.5398); background luminance 0.2975 ± 0.078
  - caption 8 "I don't feel good in" (8.9-9.4 s): contrast 1.2689 -> 10.4503 with pill (tried: shadow_stroke 2.4568, box 3.654, pill 10.4503); background luminance 0.2897 ± 0.1112
  - caption 9 "my body." (9.4-9.9 s): contrast 2.3836 -> 7.3718 with shadow_stroke (tried: shadow_stroke 7.3718); background luminance 0.3048 ± 0.0857
  - caption 10 "I don't feel good." (9.9-10.3 s): contrast 1.2526 -> 10.4503 with pill (tried: shadow_stroke 2.4778, box 3.6729, pill 10.4503); background luminance 0.2851 ± 0.1099
  - caption 11 "Like," (10.3-10.7 s): contrast 2.4403 -> 7.4855 with shadow_stroke (tried: shadow_stroke 7.4855); background luminance 0.2973 ± 0.0829
  - caption 12 "what's the first step to" (10.7-12.2 s): contrast 1.2416 -> 4.7076 with box (tried: shadow_stroke 3.4357, box 4.7076); background luminance 0.1469 ± 0.1301
  - caption 13 "do about getting motivated?" (12.2-13.3 s): contrast 2.0985 -> 5.5403 with shadow_stroke (tried: shadow_stroke 5.5403); background luminance 0.0857 ± 0.1561
  - caption 14 "I really tell them," (13.3-13.7 s): contrast 2.2982 -> 7.1972 with shadow_stroke (tried: shadow_stroke 7.1972); background luminance 0.2193 ± 0.1876
  - caption 15 "like," (13.7-13.7 s): contrast 3.2719 -> 8.9847 with shadow_stroke (tried: shadow_stroke 8.9847); background luminance 0.1247 ± 0.1462
  - caption 16 "look in the mirror until" (13.7-14.6 s): contrast 1.357 -> 6.2958 with box (tried: shadow_stroke 4.2319, box 6.2958); background luminance 0.2166 ± 0.1847
  - caption 17 "you feel uncomfortable." (14.6-15.5 s): contrast 2.07 -> 6.7103 with shadow_stroke (tried: shadow_stroke 6.7103); background luminance 0.2546 ± 0.2026
  - caption 18 "Because when you feel uncomfortable," (15.5-17.4 s): contrast 2.2843 -> 5.814 with shadow_stroke (tried: shadow_stroke 5.814); background luminance 0.0797 ± 0.1384
  - caption 19 "that's when you're actually going" (17.4-18.3 s): contrast 2.5556 -> 7.712 with shadow_stroke (tried: shadow_stroke 7.712); background luminance 0.1793 ± 0.1816
  - caption 20 "to make a change." (18.3-19.0 s): contrast 4.2003 -> 10.3617 with shadow_stroke (tried: shadow_stroke 10.3617); background luminance 0.069 ± 0.131
  - caption 21 "I actually think this is" (19.0-20.0 s): contrast 2.2961 -> 7.1927 with shadow_stroke (tried: shadow_stroke 7.1927); background luminance 0.2251 ± 0.1822
  - caption 22 "a higher up wellness quote." (20.0-20.9 s): contrast 2.3933 -> 7.3913 with shadow_stroke (tried: shadow_stroke 7.3913); background luminance 0.2098 ± 0.1789
  - caption 23 "I'm about to steal a" (20.9-21.5 s): contrast 3.1882 -> 8.8467 with shadow_stroke (tried: shadow_stroke 8.8467); background luminance 0.1119 ± 0.1674
  - caption 24 "shout out," (21.5-21.8 s): contrast 2.8696 -> 8.2965 with shadow_stroke (tried: shadow_stroke 8.2965); background luminance 0.1589 ± 0.157
  - caption 25 "Michael." (21.8-22.2 s): contrast 3.1886 -> 8.8473 with shadow_stroke (tried: shadow_stroke 8.8473); background luminance 0.1344 ± 0.1449
  - caption 26 "The pain of changing has" (22.2-22.3 s): contrast 2.4671 -> 7.5387 with shadow_stroke (tried: shadow_stroke 7.5387); background luminance 0.2008 ± 0.1748
  - caption 27 "pain of changing." (26.2-26.9 s): contrast 2.1151 -> 6.8089 with shadow_stroke (tried: shadow_stroke 6.8089); background luminance 0.2784 ± 0.168
- caption group 0 (And...) not shown: a headline is on screen
- caption group 1 (who's...) not shown: a headline is on screen
- caption group 2 (I...) not shown: a headline is on screen
- caption 20: no free place in the safe area: kept at the default and the contrast fix is applied
- caption group 30 (to...) not shown: a headline is on screen

## Camera: zoom, blur, cutouts

- Motion personality: **snappy** (drawn with the seed); 13 zoom moves, 1 shake, 2 blur, 1 cutout.
  - zoom 0.0-2.9 s: feel_push 1.12 -> 1.12 (none): nothing changed for 2.9 s (energy 3 allows 2.1 s) and no zoom change fits: a slow push
  - zoom 0.0-5.9 s: feel_push 1.12 -> 1.12 (none): a long stretch with nothing else happening: slow push-in
  - zoom 5.9-6.1 s: punch_in 1.12 -> 1.12 (power3.out): a punch word: punch-in on the word
  - zoom 7.1-7.6 s: punch_out 1.12 -> 1.12 (power2.inOut): after the punch line: ease back
  - zoom 11.3-11.3 s: cut 1.12 -> 1.0 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 11.3-12.4 s: reaction 1.0 -> 1.08 (none): a reaction shot is kept and slowly zoomed in
  - zoom 12.4-12.4 s: cut 1.08 -> 1.0 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 14.9-15.0 s: punch_in 1.0 -> 1.12 (power3.out): a punch word: punch-in on the word
  - zoom 15.9-16.4 s: punch_out 1.12 -> 1.0 (power2.inOut): after the punch line: ease back
  - zoom 19.0-19.1 s: cut 1.0 -> 1.12 (none): a cut in the clip: the framing alternates wide / medium
  - zoom 19.1-19.1 s: beat 1.12 -> 1.12 (none): a new beat: medium, as a jump cut
  - zoom 21.0-21.5 s: calm 1.12 -> 1.0 (power2.inOut): a calm sentence or a list: wide
  - zoom 22.2-22.2 s: cut 1.0 -> 1.0 (none): a cut in the clip: the framing alternates wide / medium
  - blur 0.0-2.6 s: 28 px: hook: headline over a blurred background (no room behind the person)
  - headline 0.0-2.6 s: "take action immediately" (no room behind the person: headline over a blurred background)
  - blur 21.0-22.0 s: 20 px: energy is rising before the key point: the background blurs 0 to rising_px
  - cutout 22.3-24.3 s: cutout_on_bg (key_point) headline "The pain of changing"
  - shake 24.6-24.7 s: micro shake on the key-point punch word (snappy)
- headline at 22.3 s is squeezed: little room above the head

## Graphics: cutaways, pop-ins, transitions

- 1 cutaway scene(s) (12% of the time), 0 pop-in(s), 2 transition(s).
  - scene 6.6-9.9 s: phone_quote in a phone (decor: glow; motion slide_up_blur) - sentence 1 is quote: phone_quote cutaway (phone) - items: I get comments all the time that are like | yo like | I don't feel good in my body
  - transition 6.6-6.9 s: whip_pan (face_to_scene, 10 frames)
  - transition 9.6-9.9 s: zoom_through (scene_to_face, 8 frames)
- left out: sentence 8 (compare_split): this is the key point; only a number_fact may cut away here
- left out: pop-in "mirror": no icon in the library fits "mirror"
- left out: pop-in "Michael": a scene, cutout or headline is on screen

## Pacing, hook, ending

- Pause trimming: 2 cut(s), 1.15 s saved; pauses kept longer: 22.3-23.4 s kept 0.25 s.
- Hook checklist (first 3 s):
  - frame 0: face visible and already zoomed to medium: pass
  - a caption or headline by 0.3 s: pass
  - one strong element within 1.5 s: pass
  - a transition or framing change by 3 s: pass
- Pacing: 2 stretch(es) were longer than their energy allows; 1 fixed; 0.0-2.9 s slow_push.
- 1 optional event(s) dropped just before the key point.
- Loudness rules: nothing to add.
- Ending: 0.017 s after the last word (too short); captions in the ending keep only the CTA verb as emphasis.
- Reaction shots (the other person between two shots of the same person): 11.3-12.4 s.
- loudness range 2.0 LU is below 4: a calm, even speaker, so the pacing gaps are 0.85 times shorter
- 1 stretch(es) are longer than the pacing rule allows and could not be fixed (a blurred background with a headline, or a pop-in, needs a headline or an object there): 22.3-26.2 s
- 1 event(s) dropped in the 0.5 s before the key point so that it hits harder: feel_push
- ending: only 0.02 s after the last word (the rule is 0.5 s): a loop will not be clean
