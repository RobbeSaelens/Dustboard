# Install Dustboard as an app

Dustboard can be installed on a phone or computer so it opens in its own window, like an app, and it can send
you a push notification when the robot needs you (stuck, bin full, cleaning done).

## The one rule: you need https

Browsers only allow installing and push notifications on a secure address. That means one of these:

- `https://...` (any address that starts with https)
- `http://localhost:8799` (only on the computer that runs Dustboard)

A plain `http://192.168.1.20:8799` address on your home network is **not** secure, so the phone will not offer to
install it and push will not turn on. Dustboard still works there, just not as an app.

### Easy way to get https at home: Tailscale

[Tailscale](https://tailscale.com) is free for personal use. Install it on the computer that runs Dustboard and on your phone,
sign in to both, then on the Dustboard computer run:

```bash
tailscale serve --bg 8799
```

Tailscale prints an address like `https://my-computer.my-tailnet.ts.net`. Open that on your phone. It is https, and only
your own devices can reach it. (You may need to turn on HTTPS certificates once in the Tailscale admin page.)

## Install

- **iPhone / iPad (Safari):** open the https address, tap Share, then "Add to Home Screen". Open Dustboard from the new icon.
- **Android (Chrome):** open the https address, then Settings in Dustboard, "Install as an app and push", "Install app". Or use the Chrome menu, "Install app".
- **Computer (Chrome, Edge):** open the address, use the install icon in the address bar, or Settings, "Install app".

## Turn on push notifications

Push is optional and needs one extra package on the computer that runs Dustboard:

```bash
pip install "dustboard[push]"
```

With pipx: `pipx inject dustboard pywebpush`. With Docker, add `pywebpush` to the image's install line. Then restart Dustboard.

Then, on each device you want notified: open Dustboard over https, go to Settings, "Install as an app and push", and press
**Enable push**. Allow notifications when the browser asks. **Send test push** checks that it works. **Disable push** turns it
off for that device. On iPhone, push only works after you have added Dustboard to the Home Screen (iOS 16.4 or newer).

Up to 20 devices can be subscribed. Dustboard removes a device by itself when the push service says it is gone.

## What is stored and what is sent

- Dustboard makes a key pair once. The private key stays in your Dustboard settings file and is never shown in the browser
  or written to the log. The public key is given to your browser so the push service knows the messages come from your Dustboard.
- A push message carries the same short text as the other notifications, for example "Robo is stuck". It travels through your
  browser's push service (Google, Mozilla or Apple), encrypted so only your device can read it.
- Each subscribed device is stored in your settings file (a web address of its push service plus two keys).

## What the app keeps offline

Only the plain look of the page: fonts, the style sheet, the logo and icons. Robot data and the dashboard itself are never
stored. If Dustboard is not reachable, you see a short "not reachable" page with a Try again button.

## If something does not work

- No "Install app" button: you are probably on plain http. Use the https address.
- "Push is not installed": run the pip command above, then restart Dustboard.
- "Notifications are blocked": allow them for this site in the browser's site settings, then press Enable push again.
- Changed the Dustboard address (new https name)? Install and enable push again from the new address. Subscriptions belong to one address.
