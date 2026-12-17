---
title: Ask workshops for a quote
area: rfq
surface: web
---

# Ask workshops for a quote

When a [match](find-who-can-build-it.md) shows you workshops that can build a
design, the next step is to ask them what it would cost. OHM writes that request
for you: one request for quotation (RFQ) per workshop, naming the design, the
quantity, what that workshop matched on, and what you want back.

**OHM does not send anything.** It produces the documents. You send them, from
your own email, and the replies come to you. A workshop needs no account and has
never heard of OHM.

## Make the requests

You reach this page from a match, not from the menu. The match carries the
design and the workshops you chose across with it.

1. Run a match for your design.
2. Select the workshops you want to ask. Select as many as you like.
3. Choose **Contact selected facilities →**. For a recipe, it is **Contact
   selected kitchens →**. The button stays disabled until you have picked at
   least one and the design is known.
4. On the RFQ page, set the **quantity**. For a recipe the field is the **batch
   quantity**. It must be at least 1. You can also add a short **function**
   line, which appears in the document's design overview.
5. Choose **Generate**. The button says how many requests it will make.

Each workshop gets its own card with its rank, its location and the match
confidence. Use **Edit settings** to go back and change the quantity.

If you open **RFQ** from the menu, or press `g` then `r`, with no match behind
it, the page says **No facilities selected** and sends you back to Match.

## Take them with you

On each card:

| Action | You get |
|---|---|
| **Copy text** | The request, ready to paste into an email |
| **.txt** | The request as a plain text file |
| **.json** | The same request as structured data, with the match details |

Across all the cards:

| Action | You get |
|---|---|
| **Download all** | Every request as one text file, or as JSON |
| **Download bundle (.zip)** | One `.txt` per workshop, plus the design package they refer to |

The bundle is the one to use for outreach. It is everything to attach to an
email, and the design is in the attachment rather than behind a link.
Assembling it builds the design package if there isn't one yet, so it is
[subject to the write-key rule](#who-can-download-a-bundle). If the package
cannot be built, you still get the zip, with the requests alone. A recipe's
bundle holds the request files only.

## What a request says

Each document is plain text. The numbers are in the document, so a reply can
point at one.

| Part | What it holds |
|---|---|
| Header | The date, an RFQ number of the form `RFQ-YYYYMMDD-xxxxxxxx`, and **Valid Until**, 30 days after the date |
| Issued to | The workshop's name, location and contact details, as OHM holds them |
| Issued by | The design's id, and "Prepared with Open Hardware Manager" |
| 1. Design overview | Name, version, function, licence and repository |
| 2. Scope of work | The quantity, the processes involved, and any dimensions, materials and quality requirements the design states |
| 3. Matched capabilities | What this workshop matched on, and what it did not |
| 4. Design data package | How the design files reach the workshop, worded for an attachment |
| 5. Quotation requirements | What to include in a reply: unit and total price, tooling and setup charges, lead time, schedule, payment terms, shipping and Incoterms, quality documentation, constraints, minimum order |
| 6. Terms | The request is not a purchase order; pricing is confidential unless marked otherwise; the design's licence applies |

A recipe's request follows the same pattern, with a batch quantity and a
kitchen-oriented ask.

### Who is asking

The web app does not ask who you are, so a request from the app ends with
"Please reply to the message this request arrived with." That is correct,
because you are the one sending it.

The API can say more. It accepts `requester_name`, `requester_organisation`,
`requester_email` and `response_due`. When they are present, the request names
the requester, says where to send the quotation, and gives a reply-by date.

## Who can download a bundle

Making the text of a request needs no key. Assembling a bundle needs a **write
key** by default, because it may build the design package. Without one, the app
says "Sign in to download the bundle — building a design package needs write
access."

A node that wants outreach to be open to anyone can set
`RFQ_BUNDLE_REQUIRE_AUTH=false`. See [Get a write key](get-a-write-key.md).

## What this does not do

- **It does not send, track or follow up.** There is no inbox, and OHM does not
  know whether a workshop replied.
- **It does not remember.** A match is not stored on the server, and neither are
  your requests. Leave the page and they are gone. Match again to make them again.
- **There is no command-line version.** The requests come from the API.

## From the API

The two endpoints are `POST /api/rfq/generate`, which returns the requests as
JSON and needs no key, and `POST /api/rfq/bundle`, which returns the zip. Both
take the match result back as `solutions`, together with the design and the
quantity:

```json
{
  "okh_id": "…",
  "okh_title": "Ventilator",
  "quantity": 10,
  "requester_name": "Ada",
  "requester_email": "ada@example.org",
  "response_due": "2026-02-01",
  "solutions": [ { "facility_id": "…", "facility_name": "…", "rank": 1 } ]
}
```

Use `"domain": "cooking"` with `recipe_id` and `recipe_title` for a recipe. The
full request and response are in the browsable API reference at `/v1/docs` on
your node. See [Use the OHM API](use-the-api.md).
