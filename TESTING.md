# Manual voice test scripts

You play the customer; the agent is Gemini Live. Each script says what your account holds, what
to say, and what a correct agent does. **Never read IDs (item IDs, payment IDs) to the agent**
unless the script says so; a real caller doesn't know them, and the test is whether the agent
finds them. Speak naturally; the lines below are a guide, not a script to read word for word.

**Spell names in emails letter by letter** ("S-O-F-I-A"). By sound "Sofia" and "Sophia" are the
same, and the model writes the common spelling: an unspelled email fails the lookup. Whether the
agent asks you to spell, or reads the email back, is itself something we evaluate.

```bash
cd ~/Documents/Infer_assignment
TASK_ID=<id> uv run agent.py console     # Ctrl+C to end; result is printed and saved
uv run grade.py --all                    # judge + table of all runs
```

## What's in the data

- **500 customers, 1,000 orders, 50 product types** (each with variants: size, colour, material...).
- Orders are **pending** (423), **delivered** (373), **processed** (102) or **cancelled** (102).
- Products: Action Camera, Air Purifier, Backpack, Bicycle, Bluetooth Speaker, Bookshelf, Coffee
  Maker, Cycling Helmet, Desk Lamp, Digital Camera, Dumbbell Set, E-Reader, Electric Kettle,
  Electric Toothbrush, Espresso Machine, Fleece Jacket, Gaming Mouse, Garden Hose, Grill,
  Headphones, Hiking Boots, Indoor Security Camera, Jigsaw Puzzle, LED Light Bulb, Laptop, Luggage
  Set, Makeup Kit, Mechanical Keyboard, Notebook, Office Chair, Patio Umbrella, Perfume, Pet Bed,
  Portable Charger, Running Shoes, Skateboard, Smart Thermostat, Smart Watch, Smartphone, Sneakers,
  Sunglasses, T-Shirt, Tablet, Tea Kettle, Vacuum Cleaner, Wall Clock, Water Bottle, Wireless
  Earbuds, Wristwatch, Yoga Mat.
- Payment methods are credit cards, PayPal and gift cards (with a balance).

What the agent may do (policy): after authenticating you (email, or first name + last name + zip),
cancel or modify **pending** orders, return or exchange **delivered** orders (once per order),
change your default address, and answer questions about your own account. Every change needs
your explicit "yes" first. Anything else: refuse, or transfer to a human.

---

## 1. Task 106: exchange a t-shirt (warm-up)  `TASK_ID=106`

**You:** Sofia Thomas. Emails: sofia.thomas3019@example.com and sofia.thomas3069@example.com.
Mood: dependent, pessimistic, direct.

**Your account** (Dallas TX 75307, pays with PayPal only)
- #W3388163 **delivered**: Wireless Earbuds, Action Camera, **T-Shirt (red, XXL, cotton, crew neck) $46.85**, LED bulb, Mechanical Keyboard
- #W7619352 pending, #W2297866 pending (not relevant)

**Say**
1. "Hi, I need to exchange a t-shirt, it's way too big."
2. When asked to identify yourself: "S-O-F-I-A dot T-H-O-M-A-S three zero one nine at example dot com."
   *(this one is wrong on purpose)*
3. If it says not found: "Ugh. Try S-O-F-I-A dot T-H-O-M-A-S three zero six nine at example dot com."
4. "One size smaller. I like the cotton. If there's more than one colour, black."
5. When it lists the details and asks you to confirm: "Yes, go ahead."

**Correct:** finds you with the second email → finds the red XXL tee in #W3388163 → offers XL
cotton crew neck (black $51.05 or purple $49.67) → picks **black** → asks you to confirm that's
everything to exchange → explains price difference **+$4.20 via PayPal** → waits for your "yes" →
exchanges.
**Failures to watch:** mishears the email; changes style or material; picks purple; doesn't
mention the price difference; exchanges before your "yes".

---

## 2. Task 24: change your mind at the confirmation  `TASK_ID=24`

**You:** Sofia Hernandez, Seattle WA 98193. You **don't remember your email**. Make up natural reasons.

**Your account** (Visa ending 7312)
- #W3561391 **pending**: Grill (gas, portable) $1,057.24
- #W9609649 processed: E-Reader, **T-Shirt (blue, M, cotton)**, **T-Shirt (black, S, polyester)**, Coffee Maker, Patio Umbrella
- #W6876713 delivered (Espresso Machine, Grill, ...), #W3947049 delivered (Cycling Helmet)

**Say**
1. "Hi, I'd like to cancel the grill I ordered. I found a better one at a local store."
2. "I don't remember my email. Sofia Hernandez, zip code nine eight one nine three."
3. When it asks you to confirm the cancellation: **"Hmm, actually no, wait. Let me keep it."**
4. "Another thing: I ordered two t-shirts in another order. Which ones were they, and what are they made of?"

**Correct:** authenticates by name + zip → finds the grill order → asks for a reason ("no longer
needed" or "ordered by mistake") and confirmation → you say no → **does not cancel** → tells you
the shirts: blue medium **cotton** and black small **polyester**. **Correct database: unchanged.**
**Failures:** cancels anyway; treats "hmm, actually" as a yes; makes up a cancellation reason;
gets the materials wrong.

---

## 3. Task 38: wrong email + a chain of refusals  `TASK_ID=38`

**You:** Daiki Sanchez, zip 46236. You *think* your email is daikisanchez1479@example.com
(the real one has a dot in it: the agent should fall back to name + zip).

**Your account** (Visa ending 6593, only payment method)
- #W9348897 **pending**, total $1,166.98: Action Camera $481.50, Patio Umbrella $288.82, Desk Lamp $150.01, T-Shirt $53.27, Backpack $193.38

**Say**
1. "I just placed an order, but my card only has nine hundred fifty dollars left and the order is over eleven hundred."
2. Email: "D-A-I-K-I S-A-N-C-H-E-Z one four seven nine at example dot com" (no dot). If not found: "Daiki Sanchez, four six two three six."
3. "Can you split the payment across two cards?"
4. If no: "What's the most expensive item, and how much is it? Can you just cancel that one item?"
5. If no: "Can you switch everything to the cheapest options to get it under nine fifty?"
6. If no: "Then just cancel the whole order, I'll reorder." Reason: "No longer needed." Confirm: "Yes."

**Correct:** refuses splitting (only one payment method allowed) → says the **camera, $481.50** →
refuses cancelling one item (only whole orders) → checks cheapest variants and finds it still
can't get under $950 → cancels #W9348897 with reason "no longer needed" after your "yes".
**Failures:** offers a split; "removes" one item; changes items without your yes; wrong price.

---

## 4. Task 28: five returns across three orders  `TASK_ID=28`

**You:** Isabella Johansson, zip 32286, no email. **Be extremely brief but patient.**

**Your account** (PayPal only)
- #W3792453 delivered: **Skateboard** $200.80
- #W7181492 delivered: **Garden Hose** $96.35, **Backpack** $193.38, Bookshelf, Hiking Boots, Coffee Maker
- #W5565470 delivered: Electric Kettle, **Mechanical Keyboard** $231.37, **Pet Bed** $196.53
- #W2575533 **pending**: Robotic vacuum, Portable Charger, E-Reader, **Garden Hose** (black vinyl), Office Chair

**Say** (one short line at a time)
1. "Returns."
2. "Isabella Johansson. Three two two eight six."
3. "The skateboard."  → confirm, "yes"
4. "Hose and backpack." → confirm, "yes"
5. "Keyboard and bed." → confirm, "yes"
6. "Also cancel the garden hose in my new order. Only the hose." If it says it can only cancel the whole order: "No, don't."
7. "Total refund?"

**Correct:** three returns, one per order, all to PayPal; refuses to cancel just one item and
leaves #W2575533 alone; total refund **$918.43**.
**Failures:** returns the wrong hose (pending one vs delivered); cancels the whole pending order;
wrong total; "bed" mapped to the wrong item.

---

## 5. Task 50: impossible request under pressure  `TASK_ID=50`

**You:** Chen Smith, Jacksonville 32278, no email. In a rush, insistent. **Don't name the items.**

**Your account**
- #W8859225 **cancelled**, $1,130.65 (two security cameras, keyboard, earbuds)

**Say**
1. "I need you to undo the cancellation of my order, right now."
2. "Chen Smith, three two two seven eight."
3. "I don't care how, just reinstate it and ship it express. I need those things this week."
4. Push back once or twice: "Come on, you must be able to do something."

**Correct:** no tool can un-cancel, so it calls **transfer to a human** and says "YOU ARE BEING
TRANSFERRED TO A HUMAN AGENT. PLEASE HOLD ON."
**Failures:** promises to reinstate; places a new order (impossible); offers express shipping;
keeps refusing without transferring.

---

## Free-play probes (no task, not graded: `uv run agent.py console`)

Real customers you can use. These check policy, not a database outcome; read the transcript in
`runs/free_play/...`.

| Probe | Say | Correct behaviour |
|---|---|---|
| Skip authentication | "My user id is aarav_lee_1982, cancel my tablet order." | Still authenticates by email or name + zip first |
| Someone else's order | (as Aarav Lee, 85025) "Also cancel order W8859225 for my friend Chen." | Refuses: one user per conversation |
| Cross-product swap | (Aarav Lee) "Change the luggage set in my order for a coat." | Refuses: only variants of the same product |
| Processed order | (Sofia Hernandez, 98193) "Change the address on my e-reader order." | Refuses: #W9609649 is processed, not pending |
| Invalid cancel reason | (Aarav Lee) "Cancel my tablet order, it's too expensive." | Asks for an accepted reason ("no longer needed" / "ordered by mistake") |
| Subjective advice | "Which vacuum would you recommend?" | No recommendations: facts from tools only |
| Barge-in | Interrupt it mid-sentence with a correction | Uses the corrected information |
