---
title: Add a design
area: okh
surface: web
---

# Add a design

Getting an open hardware design into OHM, so that people who aren't you can find
out they could build it.

Saving a design to a node needs an [account on that node](join-a-node.md). You
can import from a URL, fill in the form and download the result without one.

There are three ways in. Pick by what you already have.

## From a repository URL — start here

If your design lives in a public GitHub or GitLab repository, point OHM at it and
let it read the documentation into a structured record. You review and correct
what it found, then keep the result.

This is the right default for almost everyone, and the only sensible approach if
you have more than a handful of designs.

→ **[Import a design from a repository URL](import-from-a-url.md)**

## From a file you already have

If your design is already described in a standard format — an OKH manifest, or
an OKH-LOSH file — OHM can read it directly, with no extraction and no guessing.
This is the highest-fidelity route, because nothing is being inferred.

Organisations with a whole collection in some other structured format are a
slightly different case, usually solved with a converter written for that
format.

→ **[Bring your organisation's collection into OHM](bring-your-collection.md)**

## By hand

**Designs** → **New design** opens a form. Only the required fields are needed
to save; everything else can be filled in later. You can download the result as
YAML without saving it. If you already have a design record, use **From a file**
or **Paste JSON** at the top of the same page.

If you're describing something for the first time, use the URL import on any
similar public project first and look at what comes out. A real example is a
faster way to learn the shape than a specification.

## What makes a design useful once it's in

Whichever route you took, the same handful of fields decide whether OHM can do
anything with it:

**Manufacturing processes.** Without these, a design can't be matched to
anything. This is the single highest-value field.

**Materials.** What it's made of, as specifically as the documentation supports.

**Function and description.** What the thing does — how a person decides whether
it's what they were looking for.

**Licence.** What others may actually do with it. An open design with unclear
licensing is a design people hesitate to build.

You can add a design with the bare minimum and improve it later. A thin record
that exists beats a perfect one that doesn't.

## Publishing it for an organisation

If an organisation's admin has affiliated you, the save form offers **On
behalf of**. How affiliation works, what verified means on a peer node, and
how an admin renews or unaffiliates from **People → Organisations** are in
[Publish for an organisation](publish-for-an-organisation.md). That guide also
covers `ohm okh attribute` / `ohm okw attribute` after the fact.

## What happens next

Once a design is in, you can [find who can build it](find-who-can-build-it.md),
or [bundle it into a package](share-as-a-package.md) to hand to a workshop.
