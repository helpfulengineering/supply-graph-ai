---
title: Signing in, accounts and keys
area: identity
surface: web
---

# Signing in, accounts and keys

Reading OHM needs none of these. You need one to **save** something, to run
scripts, or to look after a node.

## Which one do you need?

| You want to | You need | How to get it |
|---|---|---|
| Browse designs and facilities, or run a match | Nothing | |
| Add a design, list a facility, save your work | **An account** | [Create an account](#an-account) |
| Get back in after forgetting your password | **Your recovery code** | [It was shown when you made the account](#a-recovery-code) |
| Have a script, or the command line, write to a node | **A key** | [Create one on your account page](#a-key-for-a-script) |
| Set up a node you run | **A setup link** | [The installer prints it](run-your-own-node.md#then-configure-it) |
| Look after a node from the browser | **An account that is an admin** | [An admin makes it one](#if-you-are-an-admin) |

If you use OHM in a browser and do not run the node, an account is all you need.

## An account

An account is a username and a password. Choose **Create account** at the top of
any page. You are signed in straight away, and stay signed in on that browser.
Next time, choose **Sign in**.

- **It works on one node.** The form names the node and who runs it. Another node
  needs its own account.
- **You may need an invite.** Each node decides who can join. If there is no form,
  the page says why and who to ask.
- **You can change your password** on your account page. That signs you out in
  every other browser.
- **No email address is asked for**, so a lost password is not reset by email. Save your
  recovery code.

[Join a node](join-a-node.md) goes through it step by step.

## A recovery code

You see it once, right after you create an account. Save it somewhere other than
that browser. If you downloaded it, the file is `ohm-recovery-code.txt`.

It sets a new password if you forget yours: choose **Sign in**, then **Forgot your
password?** It works once, and you get a new one in return. It is not a password
and not a key, so it does not work in the sign-in form.

If you have lost both the password and the code, ask whoever runs the node for a
[password reset link](join-a-node.md#lost-your-recovery-code). You keep the account.

## A key for a script

A key lets a program act as you. You never need one to use the website.

Sign in, choose your name at the top of the page, and create a key there. It is
shown once. Give it to the `ohm` command as `OHM_API_KEY`, or send it as
`Authorization: Bearer <key>`.

It can read and write what you can, and never has admin access. It expires, and
you can renew or revoke it on the same page. Changing your password leaves your keys
working. Setting a new one with your recovery code turns them all off.

If you run the node, a script can have [an account of its own](get-a-write-key.md#add-a-script)
instead, so that it does not depend on yours.

See [Use the ohm command line](use-the-cli.md#signing-in) and
[Use the API](use-the-api.md#authenticating).

## If you are an admin

An admin [makes your account an admin](manage-people.md#make-someone-an-admin). You sign
in as before. When you open **Settings**, or do something else only an admin can, OHM asks
for your password again.

- **It stays unlocked in that browser** until 30 minutes pass without admin work, or 4
  hours after you entered your password. **Lock now** ends it at once, and so does signing
  out.
- **If it locks while you are filling in a form**, OHM asks for your password and then sends
  the same form. What you typed stays.
- **Your password needs at least 15 characters.** If yours is shorter, OHM asks you to
  choose a longer one the first time you unlock.
- **You cannot make an admin key in the browser.** Scripts that need one get it from the
  command line, with an existing admin key.

## The admin key

Only the person who runs a node has this. The installer saves it in
`~/.ohm/<name>-secrets.env`, as `API_KEYS`. If you set the node up another way, it is the value
you gave `API_KEYS`.

It can change every setting on the node and works from anywhere, so keep it for setup,
for scripts and for emergencies. For everything else, sign in as yourself: the installer's
[setup link](run-your-own-node.md#the-first-admin) makes you an admin without it. To use it in the browser, choose **Sign in**, then **Use an admin or script key**. It lasts until
you close that tab.

See [Get a write key](get-a-write-key.md) for giving a script a narrower key.

## If something is refused

- The sign-up, sign-in or recovery form says no:
  [Troubleshooting](troubleshooting.md#someone-cant-sign-up-sign-in-or-recover).
- You are signed in and still cannot do something:
  [What a refusal means](roles-and-permissions.md#what-a-refusal-means).
