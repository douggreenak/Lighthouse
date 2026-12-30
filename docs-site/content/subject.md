# Select subject, sky and background

*Select subject* outlines the subject you click and uses the outline as the mask of a new local adjustment. *Select sky* and *Select background* work the same way.

1. Open a photo and the **Masks** panel.
2. Choose *Select subject*.
3. The first time, Lighthouse asks to download a model file (a few hundred MB) from GitHub. Choose *Download*. This happens once.
4. Rest the pointer on the photo: what a click there would select is outlined in red. Click the subject.
5. A few seconds later the outline appears and a new **Subject** adjustment is added. Set its sliders as usual. *Invert the mask* adjusts everything else instead.

![After choosing Subject, Lighthouse asks you to click it on the photo.](shot:subject_click)

![One click on the trunk: it is outlined to its edges, and only it gets brighter.](shot:subject_done)

## Sky and background

- **Select sky** needs no click. Lighthouse finds the sky, by day or at night, and adds a new adjustment for it. If the photo has no sky it says so.
- **Select background** asks you to click the subject, then adds that outline with *Invert the mask* switched on, so the adjustment applies to everything else.

## Privacy

The subject is found on your computer. The photo is not sent anywhere. The only network use is the one-time model download.

## Limits

- The outline follows what the model sees as one object. If it picks the wrong thing, remove the adjustment and click somewhere else on the subject.
- Where the outline takes in too much, use **Erase with brush**. Where it misses a piece, use **Combine with another mask**, *Add to the mask*, *Brush*; see [Combining masks](local.html).
- A blurred bright wall or a reflection can pass for sky. Use **Erase with brush** on what should not be in it.
