---
title: Join a node
area: identity
surface: web
---

# Join a node

You can read OHM without an account. Browsing designs, searching facilities,
running a match: none of it needs an account. An account is what lets you
**write**: add a design, list a facility, save a match. Not sure whether you need
an account or a key? See
[Signing in, accounts and keys](signing-in-accounts-and-keys.md).

Whether you can make one yourself is a setting the operator stores: `open`,
`invite`, or `closed`. That choice overrides the security mode. Unset,
`peacetime` and `crisis` are open and `shielded` is closed. An operator can
open registration on a shielded node, or close it on a peacetime one.

## Create an account

Choose **Create account** at the top of any page, or go to `/register`.

1. **Choose a username.** You sign in with it. 3 to 32 characters: letters,
   digits, dots, underscores and hyphens. It is not an email address.
2. **Choose a password** of at least 10 characters. One that many people use,
   such as `password123`, is refused. **Show** lets you check what you typed.
3. **Choose a display name.** This is what other people see on what you share.
   It does not have to be your real name.
4. **Save your recovery code.** It is shown once, on the page after the form.
   Copy it or download it (`ohm-recovery-code.txt`) and keep it somewhere other
   than this browser. If you forget your password, it is how you get back in by
   yourself.

You are signed in from then on. If a page told you that you need an account, you
return to that page. On Generate, and where your session ended while you were
filling in a form, the box opens on top of the page and your work stays where it
is.

The account works only on the node that made it, which the form names along with
who runs it. Another node needs its own account. Nobody asks for your email
address, so nobody can email you a reset link either. That is why the recovery
code matters.

### If there is no form

- **"An invite is required."** The node is set to `invite`. Open the link you
  were sent, `/register?invite=...`. It works until it expires, is revoked, or
  runs out of uses. To get one, ask the person the page names.
- **"Sign-ups are closed."** The node is set to `closed`, and an old invite link
  does not change that. Whoever runs the node can still add you
  and [send you a setup link](#if-you-were-sent-a-setup-link).

### If you were sent a setup link

A link with `/setup#` in it comes from someone who runs the node. They have added
you, so there is no sign-up to look for.

1. Open the whole link. The part after `#` is the part that matters.
2. Choose a username and a password, and change the display name if you like.
3. Save your recovery code.

The link works once and for a limited time. Do not pass it on: whoever uses it
first gets the account. If it has expired, been used or been cancelled, the page
says which, and who to ask for a new one.

## Sign in

Choose **Sign in** at the top of any page, or go to `/login`, and use your
username and password.

You stay signed in on that browser, even after closing the tab, until you sign
out, do not use it for 30 days, or 90 days pass. If that happens while you are
working, choose **Sign in again**. What you typed stays on the page.

| What you see | What to do |
|---|---|
| The username and password do not match an account | Check that you are on the right node, then check both. If you forgot the password, see below |
| Too many attempts | Wait one minute, then try again |
| The account is disabled | Contact the person the message names |

## Change your password

On `/account`, choose **Change password**, then enter your current password and a
new one. You stay signed in on this browser and are signed out in every other
one. Your keys and your recovery code keep working.

If someone else may have had your keys too, also choose **Revoke every key but
this one** on the same page.

## Forgot your password

1. Choose **Forgot your password?** on the sign-in page, or go to `/recover`.
2. Enter your **recovery code**. You saved it when you created the account. If
   you downloaded it, look for a file named `ohm-recovery-code.txt`.
3. Choose a new password.
4. Save the **new recovery code**. Each code works once, so the old one is spent.

You keep the same account and everything in it. You are signed in on this
browser and signed out everywhere else, and every key the account had stops
working.

Recovery works whether or not the node takes new sign-ups. It is turned off only
on a node in `shielded` mode, and the page then names who to contact.

No code? See [below](#lost-your-recovery-code).

## Lost your recovery code

**If you still know your password,** you can keep signing in. There is no way to
get a second copy of the code, so store the password somewhere safe.

**If you have lost both,** do not start again with a new account: you could not edit
the designs and facilities of the old one. Ask whoever runs the node for a
**password reset link**. The recovery page names them.

1. Open the link they send you. It shows your username.
2. Choose a new password.
3. Save the new recovery code.

You keep the same account and everything in it. As with a recovery code, you are
signed out everywhere else and every key the account had stops working.

Your account page then says when a link was used and which admin made it. If you see one
you did not use,
tell the person who runs the node.

## What an account does not do

It does not make your records public. New records are private, and stay that
way until you say otherwise. See
[Who can see your data](who-can-see-your-data.md).

## Your account page

`/account` shows who you are on this node: your display name, your account id,
your DID (the public identifier attached to what you publish), your sessions and
your records. You can [change your password](#change-your-password) there. **People** is for invites, members and organisations, when you
coordinate or administer them. **Settings** is for operators configuring the node.

## Keys for scripts

You do not need a key to use the website. A key is for a script or the command
line. On `/account` you can:

- **Create a key.**
- **See your keys**, when each was created, and how long each has left.
- **Renew** one before it expires.
- **Revoke** one you no longer want, or **revoke every other key** if you think
  one has leaked.

Keys expire. That is deliberate: a key that lives forever is one that is still
valid years after the laptop it was typed into was sold. The lifetime depends
on the node's posture: 180 days in `peacetime`, 365 in `crisis`, 30 in
`shielded`. That is also the longest you can ask for. A new key's expiry date is
shown when you create it.

On the command line, `ohm identity register` creates an account and prints a key,
and `ohm identity recover --code` uses a recovery code and prints a new one. The
second still prints a key for one release only.

`ohm identity password` changes the password of the account your key belongs to.
It asks for the current one, and signs out every browser.

To use a key in the browser, open **Sign in** and choose **Use an admin or
script key**. It lasts for that tab only, so an admin key pasted on a shared
machine does not outlive the window.
