# Select subject, sky and background

*Select subject* outlines the subject you click and uses the outline as the mask of a new local adjustment. *Select sky* and *Select background* work the same way and share the one model.

1. Open a photo and the **Local adjustments** section.
2. Choose *Select subject*.
3. The first time, Lighthouse asks to download a model file (a few hundred MB) from GitHub. Choose *Download*. This happens once.
4. Click the subject on the photo.
5. A few seconds later the outline appears and a new **Subject** adjustment is added. Set its sliders as usual. *Invert the mask* adjusts everything else instead.

## Sky and background

- **Select sky** needs no click. Lighthouse looks for smooth blue or overcast areas that reach the top of the photo, outlines them, and adds a new adjustment. If the photo has no sky it says so (night skies and aerial views usually count as none).
- **Select background** asks you to click the subject, then adds that outline with *Invert the mask* switched on, so the adjustment applies to everything else.

## Privacy

The subject is found on your computer. The photo is not sent anywhere. The only network use is the one-time model download.

## Limits

- The outline follows what the model sees as one object. If it picks the wrong thing, remove the adjustment and click somewhere else on the subject.
- An outline cannot be edited point by point, and it does not move with the keyboard.
- Not available in the Intel Mac app; other builds include it.
- The sky is found from colour and position, so a sky that is very dark, a sunset that fills the frame, or bright snow high in the frame can be missed or included. Remove the adjustment and try *Select background* with a click if that happens.
