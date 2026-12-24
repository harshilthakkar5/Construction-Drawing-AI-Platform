# Concrete check backlog

Worked through in order by the `concrete-check-builder` agent (`.claude/agents/concrete-check-builder.md`).
Status: `todo`, `building`, `done`, `rejected`. Write the numbers under an item when its status changes.

| # | Check | Elements | Why | Status |
|---|---|---|---|---|
| 1 | Slab openings: one drawn on the architectural plan and not on the structural plan of the same level (or the reverse), or a structural opening with no size | CE-08-10, CE-07-05 | UT Law RFIs 005 and 006 | done |
| 2 | Slab edges: the edge drawn in a different place on the architectural and structural plans | CE-08-09 | Garage slab edge questions | rejected |
| 3 | Wall layout: walls drawn in different places on the architectural and structural plans | CE-07-03, CE-07-06, CE-04-08 | 9782-a2-q51 | done |
| 4 | Drawn size against its label: a detail labels a wall or slab 8" and draws it 12" at its own scale | CE-04-08 | 9502-a3-q32 | done |
| 5 | Footing with no piles or piers on a plan whose other footings have them | CE-03-05, CE-04-01 | 8027-a2-q6 | done |
| 6 | New against demolished footing: widths or places that differ between the foundation plan and the demolition plan | CE-04-04 | 9782-a2-q50 | done |
| 7 | Trench and floor drains: a drain on the plumbing plan that the structural or architectural slab plan does not show | CE-05-03, CE-06-06 | 9782-a5-q11 | building |
| 8 | Slab on grade recess or depression: drawn by architectural (walk-in, shower, mat) with no recess on the structural slab plan | CE-06-02, CE-06-07 | 9358 questions 3 and 4 | todo |
| 9 | Anchor bolts and embed plates: a mark drawn with no row in its schedule, or a schedule row with a blank size | CE-12-01, CE-12-02 | Garage embed questions | todo |
| 10 | Stairs: a cast-in-place stair on the architectural plan with no structural detail or reference | CE-09-01 | No check covers stairs | todo |

An element number above is a starting point: check it against `packages/shared/data/rfi-library.json`.

## Results

- **1, done.** `slab_opening_conflict` (`workers/src/slab_openings.py`), run through O01 by CE-08-10, CE-07-05 and the other opening elements. 9361-garage 2 findings, both real: the shaft beside stair 05 dimensioned on A1012-B to A1016-B and absent from S1002-B to S1006-B; an opening at 7/D 3'-5 1/2" on A1013-A to A1016-A and 4'-0" on S1003-A to S1006-A. The other five sets: 0 (none marks slab openings with a crossed box and a length). 2.3 s on a three-sheet review, 0.2 s when the sheets are already read. Not built: a structural opening with no size (the garage sizes every one on the architect's slab edge plans, so all of them would be flagged).
- **2, rejected.** Only the 9361 garage has slab edge plans to compare (24 of its sheets; the other five sets: none, and an architect's floor plan draws the facade, not the slab edge). Tried twice on its 14 zone pairs. (a) Any long line drawn 3" to 2 ft apart on the two plans: 223 pairs of lines, about 16 a sheet: title block rules, beam lines against wall faces, the slope ridge; the three edge ones opened on the drawings agree. (b) Each distance the architect prints from a grid line to an edge, looked up on the structural plan: 193 distances, 90 with no structural line in that place; the three groups opened on the drawings were beams, brick and stair walls beside the opening; the slab edges themselves agree on every floor (11'-6" from grid 8). No true mismatch exists here to prove a rule on. Idea left for later: P2 is the one floor whose slab edge plans (A1012-A/B) do not print the distance from grid 8 to the east edge that A1011-B and A1013-B to A1016-B print; a check for the odd floor out would find it, but must read the civil sheets first (C300 dimensions the drive edge, in text drawn as lines).
- **3, done.** New check `wall_layout_conflict` (`workers/src/wall_layout.py`), run by default for foundation walls, shear walls, masonry walls and bearing walls. Finds a wall with a doorway on the structural plan where the architect's plan is blank. 9782 Parks: 1, real, one of the places bidder Q51 is about (a masonry wall across LOCKERS 103 on S100 and S200, not on A101). The other five sets: 0. First try (any structural wall with no line on the architect's plan) gave foundation walls under doors and pilasters, all false, so only a wall with an opening counts. Limit: the sheets line up by their walls, which works for Parks, and for zone B of 9782 Ops; elsewhere it mostly cannot tell and says nothing. Parks review of 3 sheets: 3.7 s with everything read fresh, 0.7 s after. Also made reading the grid of a dense sheet much faster (`grid.leader_target`): 9782 S101A took over 2 minutes, now about 4 s; all 4,146 grid bubbles compared on 8027, Ops, Parks and the garage land exactly where they did.
- **4, done.** New check `wall_thickness_conflict` (`workers/src/section_thickness.py`), run by default for foundation, shear, bearing and masonry walls. It measures a wall on the plan along the section symbol's own cut line and compares it with the thickness the section dimensions. 9502: 2, both real. Bidder Q32 (2/S800 says the stoop wall is 8", S200 draws it 12") and one nobody asked (4/S802 says the gym foundation wall is 2'-0", S200 draws it 20" and prints 1'-8"). The other five sets: 0; 9358's stoops measure 8.0" against 8". The backlog's own wording was wrong: the detail is drawn true, it is the plan that shows 12". First try (a printed dimension against its own drawn length) found nothing real: 98-99% are drawn true on three sets, and the rest were diagrams and typical sketches. Limit: only four details in the six sets print a wall thickness it can read, so silence elsewhere mostly means nothing to compare. 2-4 s on a review reading everything fresh, 7 s on 9782 Ops, 0.3-2 s after.
- **5, done.** New check `footing_without_piles` (`workers/src/footing_piles.py`), run by default for drilled piers, auger-cast, driven and micro piles, pile caps and spread footings. 8027: 1, real, bidder question 6 (S002 prints 30 kips at 10/A and draws no pile there; the other loaded footings have them). The other five sets: 0, and none of them prints column loads beside piles, so the check never looks there. Its first form (any footing outline with no pile) also gave two stoops, so only a footing with its own printed column load counts. 0.6 s on S002; other sheets are ruled out by their stored text.
- **6, done.** New check `footing_removal_narrow` (`workers/src/footing_removal.py`), run by default for strip and wall footings. 9782 Parks: 1, real, bidder question 50 (AD101 hatches 2'-8" strips of slab to remove on the centre lines of three 4'-0" footings on S100). The other five sets: 0, and none could have fired: only Parks has a demolition plan drawn to scale beside a foundation plan (the garage's is a scan hatched all over). Not covered: the question's second half, new footings with no removal at all. 1.8 s fresh, 1.0 s after on S100 + A101.

## Test sets

City of Madison public bid drawings, `https://www.cityofmadison.com/business/pw/contracts/documents/<file>`. Title-block
box is relX, relY, relW, relH. Read with `OCR_ENGINE=off` or the free local engine, never `google`.

| Set | Files | Box |
|---|---|---|
| 8027 | `8027 Bid Document Drawing Set.pdf` | .935 .935 .064 .06 |
| 9358 | `9358 Exhibit-A Bartillon Shelter Drawings 3-1-2024 updated.pdf` | .875 .895 .1 .06 |
| 9502 | `9502 Exhibit A - Volume 1 Drawings.pdf`, `9502 Exhibit B - Volume 2 Drawings.pdf` | .885 .885 .1 .06 |
| 9782-ops | `9782_Exhibit D - Structural (S) Series Sheets- Ops Building.pdf`, `9782_Exhibit E - Architectural, Interiors and Equipment.pdf` | .93 .955 .069 .04 |
| 9782-parks | `9782_Exhibit J - Parks Building - All Sheets (See Exhibit B for Civil).pdf` | .93 .955 .069 .04 |
| 9361-garage | `9361 Exhibit-A Drawings Volume 1 dated 10_2_2023.pdf` | .905 .88 .09 .11 |
