---
title: Find your workshop on the map
area: okw
surface: web
---

# Find your workshop on the map

Several thousand workshops are already in OHM, drawn from directories that
already existed. If you run or use a makerspace, fab lab, or university
workshop, there's a fair chance yours is one of them — without you having done
anything.

This costs nothing and needs no account.

## Look

Open the **Facilities** page. You'll see a map of every workshop OHM currently
knows about, clustered so that a few thousand pins stay legible, plus filters
down the side.

Narrow it down with:

- **Country**, **city**, and **region**
- **Process** — 3D printing, laser cutting, CNC machining, and so on
- **Source** — **OHM facilities** for records held here, **Maps of Making** for
  those read from [that map](https://mapsofmaking.org)
- **Access type** — how the space can be used

Filtering by country and then city is usually the fastest way to find a
particular place.

Or just type the name. **Search by name** sits above the filters and matches on
name, city, and country — so "lyon" finds a workshop whose own name doesn't
mention it. It ignores accents, punctuation, and word order, because "fablab
bordeaux" should find "Fablab Coh@bit IUT Bordeaux".

## Draw an area

To see every workshop in one region, switch to the **Map** view and press
**Select area**, then drag a box on the map. The list under the map becomes
exactly the workshops inside the box, and stays that way while you pan and zoom
around inside it. The filters above still apply, so a box drawn with **Process**
set to laser cutting lists laser cutters.

If you'd rather not drag, pan and zoom to the region you want and press **Use
this view as the area**. That works from the keyboard too. Press **Esc** to
abandon a box you've started, and **Clear area** to go back to listing whatever
the map is showing.

The box is saved in the page address (`?area=south,west,north,east`), so a link
to the page shows the same box. Workshops without coordinates can't be placed, so
they never appear in an area.

## Search near you

Press **Near me** and your browser asks, once, whether to share your location.
If you agree, the list becomes the workshops within a distance of you, nearest
first, with how far each one is on its card. On the Map view it also draws where
you are and the circle it is searching, and frames them.

The distance is a choice of 5, 10, 25, 50, 100 or 250, in kilometres or miles
(the browser's language picks which to start with; the **Unit** menu switches).
Changing it updates the list at once and does not ask again. The filters above
still apply. Starting Near me replaces a drawn area, and drawing an area
replaces Near me.

**Your location stays in this tab.** It is held in the page's memory so the
distance can be adjusted, and nowhere else: not in the address, not in your
browser's storage, and never sent to the node, which does the searching in your
browser from the list it already loaded. It is forgotten when you press **Clear
location**, when you leave or reload the page, and after ten minutes without
touching Near me.

Browsers sometimes can only tell where you are to within a few kilometres,
usually on a computer without GPS. If that is wider than the distance you chose,
the page says so rather than implying precision.

### If it won't work

The button appears only where the browser offers location at all. If you press
it and get a sentence instead of a list, it says what to do: allow location for
the site in your browser's settings, or try again if it timed out.

Browsers only share location with **https** pages (or `localhost`). A node
served over plain http will say so; its operator needs to enable https. One more
thing to check if you run a node: the API sends `Permissions-Policy:
geolocation=()`. That only affects pages served from the API's own address, and
the web app is a separate service, but a setup that serves both from one
address, or a proxy that adds that header to the web app, switches Near me off
without a visible error.

## If you find yourself

Two things are probably true. Your entry exists, and it's thinner than it should
be.

Most records come from directories that describe **what a space is about** —
"digital fabrication", "electronics" — rather than what it can actually produce.
That's enough to place a pin on a map, and not enough for OHM to work out
whether you could build a particular design.

That gap is the single biggest limit on how useful OHM is right now. Closing it
for your own workshop is [described here](list-or-enrich-your-facility.md).

## If you don't find yourself

You can add your workshop directly. See
[list or enrich your facility](list-or-enrich-your-facility.md).

Worth knowing first: if your space publishes its details through Maps of Making,
that information lives **at your own endpoint** and is read from there. Adding a
record in OHM is a separate thing from that, not a replacement for it, and it
doesn't move anything away from you.

It can also feed it. A record here can be served as a document the map reads, so
the two stay in step without being maintained twice — see [publish to Maps of
Making](publish-to-maps-of-making.md).

## What you can't do

There's no "claim this workshop" button, and there deliberately never will be a
global one. In a network where every instance keeps its own records, a worldwide
ownership flag would be a fiction as soon as another instance disagreed.

What exists instead is attribution, domain verification, and vouching between
peers. See [what OHM is not](../about/what-ohm-is-not.md).
