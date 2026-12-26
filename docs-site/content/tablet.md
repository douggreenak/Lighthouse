# Control from an iPad, phone or another computer

Lighthouse can serve a web page that works as a box of sliders for the open project: the tablet holds the controls, and you watch the photo on the computer's screen. It runs on your own network and needs nothing from an app store. It works on an iPad Air 1 (Safari 12) and newer browsers.

![The controls on a tablet.](assets/tablet.webp)

## Switch it on

1. In Lighthouse, {linux: press **QR** // else: press the QR code button} in the library's toolbar. *iPad and tablet companion* in the *Photo* menu does the same.
2. Scan the QR code with the tablet, or type the address shown and enter the PIN.

Both devices must be on the same network. If a bookmark on the tablet stops working, scan the code again: the address changes when another program, or a second Lighthouse window, is using the usual one.

## What you can do

- Move every develop slider: put a finger anywhere on it and drag sideways. A tap alone changes nothing, and swiping up or down scrolls. On larger screens `+` and `-` make small steps.
- While you work on a mask on the computer, the tablet shows that mask's sliders.
- Press the arrow beside a slider to reset that one, or **Reset all** for the whole photo.
- Previous and next photo, or **Library** to pick one by folder or stars.
- Stars, reject, color labels, Auto, presets, undo and redo. Undo takes back the last change, whether it was made on the tablet or the computer.

## Working together with the computer

The two stay together: sliders move on both at once, and stepping to another photo on one steps the other. Picking or changing a photo on the tablet opens it in the editor on the computer, so you can see it.

The layout adapts to phones (upright or sideways), tablets and computer screens. On a phone, the stars, labels, Auto and presets are under the **Rate** tab.

![The library and the controls on a phone.](assets/phone.webp)

## Keep it as an app

- iPad and iPhone: in Safari, press **Share**, then **Add to Home Screen**.
- Android: in the browser's menu, choose **Add to Home screen**.

It then opens from its own icon, full screen. The first time, it may ask for the PIN once more; after that it signs in by itself, also after Lighthouse was restarted, until you make a new PIN.

Lighthouse serves the page over plain HTTP on your network, and browsers keep their full app install (and opening while the computer is off) for HTTPS pages. So on Android the icon is a shortcut in the browser rather than a separate app, and the page needs the computer to be on.

## Safety

The page uses plain HTTP and is meant for your own network only. Do not forward its port to the internet. It cannot export, import or read files. Five wrong PINs pause sign-in for 30 seconds.
