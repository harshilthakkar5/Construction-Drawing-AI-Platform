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
| 7 | Trench and floor drains: a drain on the plumbing plan that the structural or architectural slab plan does not show | CE-05-03, CE-06-06 | 9782-a5-q11 | rejected |
| 8 | Slab on grade recess or depression: drawn by architectural (walk-in, shower, mat) with no recess on the structural slab plan | CE-06-02, CE-06-07 | 9358 questions 3 and 4 | done |
| 9 | Anchor bolts and embed plates: a mark drawn with no row in its schedule, or a schedule row with a blank size | CE-12-01, CE-12-02 | Garage embed questions | done |
| 10 | Stairs: a cast-in-place stair on the architectural plan with no structural detail or reference | CE-09-01 | No check covers stairs | done |
| 11 | Retaining walls: a wall section or schedule that leaves out the stem, heel, toe or footing size, or sends the top of wall or footing to a plan or civil sheet that prints none for that wall | CE-04-12, CE-04-09, CE-10-07 | Leland RFIs 008 and 009 (that set is not in the test data) | done |
| 12 | Roof slabs: a concrete roof slab whose thickness or top elevation is sent to a plan that does not print it; roof drains or curbs in different places on the architectural and structural roof plans | CE-08-14 | Garage electrical vault roof on S3010-1, first judged real; S1001-B answers it (12" slab, T/ SLAB = 97'-11") | rejected |
| 13 | Slab thickenings: a wall the plan's own note says needs a thickened slab (or the architect's masonry wall on the slab) with none drawn under it; a thickening mark with no schedule row; a thickening whose width or depth no detail gives. Thickened edges / turndowns the same | CE-06-03, CE-04-11 | 8027 S-sheets print "PROVIDE THICKENED SLAB AT ALL NON-STRUCTURAL MASONRY WALLS PER 11/S201"; the garage has a thickened slab schedule; 9782 and 9358 title such details | done |
| 14 | Tilt-up panels: panel thickness or size that differs between sheets, a panel mark with no row, an opening the structural and architectural elevations place differently | CE-07-07 | No tilt-up panels in any of the six test sets, so first see which existing wall checks also answer it | done |
| 15 | Existing checks run by default for uncovered elements they already answer (concrete strength and pad/insulation values, missing details, unused schedules, wall and level checks), no new module | CE-01-04, CE-02-03, CE-01-07, CE-04-06, CE-05-06, CE-07-09 | 51 of 120 elements run no check of their own by default; some only because the question their check hangs on starts unticked | done |
| 16 | Under-slab layers: vapor retarder thickness (mil), granular base thickness or mud mat thickness printed differently by architectural and structural, or shown by one and contradicted by the other | CE-02-02, CE-02-04, CE-02-01 | Every set prints vapor retarder and base notes; `element_value_conflict` already reads this kind of pair | done |
| 17 | Building expansion joints: a joint one discipline draws or sizes at a grid line and the other does not, or two widths for one joint | CE-01-06 | All six sets name expansion joints | rejected |
| 18 | Slab joints and pour breaks: saw cut depth, spacing or dowel size given two ways (notes, details, plan), or a joint symbol or type no detail explains | CE-06-04, CE-08-15 | All six sets print joint notes and details | done |
| 19 | Toppings and ledges: topping thickness that differs between sheets; a brick or concrete ledge whose elevation no sheet gives or two sheets give differently | CE-08-17, CE-11-07, CE-07-09 | The garage prints toppings on 55 pages; 9502's ledge elevations are a known real problem | done |
| 20 | Parapets: top of parapet elevation or height that differs between architectural and structural | CE-07-08 | Parapets are named in all six sets, on few sheets | rejected |
| 21 | A detail reference that leads nowhere, in every By element review | all 120 | It ran for 3 elements by default; its three findings were all real | done |
| 22 | Small concrete items called for and sized on no sheet: bollards, equipment, generator and dumpster pads, pole, flagpole and sign bases | CE-09-03, CE-09-07, CE-10-06, CE-10-09, CE-10-10 | "Bollard footing depth not given", "pad sizes not given" are the library's own examples | done |
| 23 | Project datum: the building's 100'-0" tied to two civil elevations | CE-01-03 | Five of eight sets print the tie | done |

An element number above is a starting point: check it against `packages/shared/data/rfi-library.json`.

## Results

- **1, done.** `slab_opening_conflict` (`workers/src/slab_openings.py`), run through O01 by CE-08-10, CE-07-05 and the other opening elements. 9361-garage 2 findings, both real: the shaft beside stair 05 dimensioned on A1012-B to A1016-B and absent from S1002-B to S1006-B; an opening at 7/D 3'-5 1/2" on A1013-A to A1016-A and 4'-0" on S1003-A to S1006-A. The other five sets: 0 (none marks slab openings with a crossed box and a length). 2.3 s on a three-sheet review, 0.2 s when the sheets are already read. Not built: a structural opening with no size (the garage sizes every one on the architect's slab edge plans, so all of them would be flagged).
- **2, rejected.** Only the 9361 garage has slab edge plans to compare (24 of its sheets; the other five sets: none, and an architect's floor plan draws the facade, not the slab edge). Tried twice on its 14 zone pairs. (a) Any long line drawn 3" to 2 ft apart on the two plans: 223 pairs of lines, about 16 a sheet: title block rules, beam lines against wall faces, the slope ridge; the three edge ones opened on the drawings agree. (b) Each distance the architect prints from a grid line to an edge, looked up on the structural plan: 193 distances, 90 with no structural line in that place; the three groups opened on the drawings were beams, brick and stair walls beside the opening; the slab edges themselves agree on every floor (11'-6" from grid 8). No true mismatch exists here to prove a rule on. Idea left for later: P2 is the one floor whose slab edge plans (A1012-A/B) do not print the distance from grid 8 to the east edge that A1011-B and A1013-B to A1016-B print; a check for the odd floor out would find it, but must read the civil sheets first (C300 dimensions the drive edge, in text drawn as lines).
- **3, done.** New check `wall_layout_conflict` (`workers/src/wall_layout.py`), run by default for foundation walls, shear walls, masonry walls and bearing walls. Finds a wall with a doorway on the structural plan where the architect's plan is blank. 9782 Parks: 1, real, one of the places bidder Q51 is about (a masonry wall across LOCKERS 103 on S100 and S200, not on A101). The other five sets: 0. First try (any structural wall with no line on the architect's plan) gave foundation walls under doors and pilasters, all false, so only a wall with an opening counts. Limit: the sheets line up by their walls, which works for Parks, and for zone B of 9782 Ops; elsewhere it mostly cannot tell and says nothing. Parks review of 3 sheets: 3.7 s with everything read fresh, 0.7 s after. Also made reading the grid of a dense sheet much faster (`grid.leader_target`): 9782 S101A took over 2 minutes, now about 4 s; all 4,146 grid bubbles compared on 8027, Ops, Parks and the garage land exactly where they did.
- **4, done.** New check `wall_thickness_conflict` (`workers/src/section_thickness.py`), run by default for foundation, shear, bearing and masonry walls. It measures a wall on the plan along the section symbol's own cut line and compares it with the thickness the section dimensions. 9502: 2, both real. Bidder Q32 (2/S800 says the stoop wall is 8", S200 draws it 12") and one nobody asked (4/S802 says the gym foundation wall is 2'-0", S200 draws it 20" and prints 1'-8"). The other five sets: 0; 9358's stoops measure 8.0" against 8". The backlog's own wording was wrong: the detail is drawn true, it is the plan that shows 12". First try (a printed dimension against its own drawn length) found nothing real: 98-99% are drawn true on three sets, and the rest were diagrams and typical sketches. Limit: only four details in the six sets print a wall thickness it can read, so silence elsewhere mostly means nothing to compare. 2-4 s on a review reading everything fresh, 7 s on 9782 Ops, 0.3-2 s after.
- **5, done.** New check `footing_without_piles` (`workers/src/footing_piles.py`), run by default for drilled piers, auger-cast, driven and micro piles, pile caps and spread footings. 8027: 1, real, bidder question 6 (S002 prints 30 kips at 10/A and draws no pile there; the other loaded footings have them). The other five sets: 0, and none of them prints column loads beside piles, so the check never looks there. Its first form (any footing outline with no pile) also gave two stoops, so only a footing with its own printed column load counts. 0.6 s on S002; other sheets are ruled out by their stored text.
- **6, done.** New check `footing_removal_narrow` (`workers/src/footing_removal.py`), run by default for strip and wall footings. 9782 Parks: 1, real, bidder question 50 (AD101 hatches 2'-8" strips of slab to remove on the centre lines of three 4'-0" footings on S100). The other five sets: 0, and none could have fired: only Parks has a demolition plan drawn to scale beside a foundation plan (the garage's is a scan hatched all over). Not covered: the question's second half, new footings with no removal at all. 1.8 s fresh, 1.0 s after on S100 + A101.
- **7, rejected.** Two attempts, nothing real to find in the six sets. By label: plumbing plans tag trench drains (TD) on 8027, 9358 and 9782 Parks. 9358's TD-1 is a tile shower channel (Schluter Kerdi-Line), which no slab plan shows, so 'missing from the slab plan' would be false there; Parks' two are existing, TD (E). By drawing: shape alone matches 225 boxes on Ops A101A (every partition is a long thin box); only boxes a trench label or keynote points at leaves partitions and dimension lines on 8027 A101 and S502 in. Where trenches could be compared they agree: all 6 on 8027 (P101 against S101) and the 5 measured on Ops (A101A against S101A), same place and length. The bidder question (9782-a5-q11) compares plumbing sheets, and the Ops set here holds only the S and A PDFs. Floor drains: structural plans do not draw them, so their absence says nothing. Worth another look only with a set that holds the plumbing sheets of a real mismatch.
- **8, done.** New check `slab_recess_not_structural` (`workers/src/slab_recess.py`), run by default for slab depressions and freezer/cooler slabs. All six sets: 0 findings. Kept because it is silent where structure answers and it fires on a drawing made in the test and on the real 9358 sheets with structure's answer hidden (A1.1B's cooler recess at 2/I; S1.1B prints T/SLAB = 99'-4" there). 9358 is the only set with a recess labelled on a plan, so its accuracy on other projects is not measured. 8027 A101 lists keynote 34 RECESSED SLAB but places it nowhere, like five other notes in that shared list: not a finding. Bidder question 3 (FS4 8" against FS7 7") stays with the AI review: FS7's value is read by OCR as a T. Question 4 is about a dumpster pad on the site plan. 3 s on A1.1B + S1.1B.
- **9, done.** Two parts. (a) New check `schedule_blank_cell` (`workers/src/schedule_blanks.py`), run on every structural sheet a By element review reads. 9782 Ops: 1, real, asked by no bidder (S002 precast load schedule: LL4 has no live or snow load, every other row prints one or a dash). The other five sets: 0. It could read 10 tables of 5+ marks in the six sets (3 on Ops S002, 6 garage, 1 9358). (b) A mark drawn with no schedule row was already `unscheduled_mark`, but EMBED SCHEDULE did not spell EP, so embeds were skipped; now they are read, and anchor bolts and embed plates run it by default. No new finding: every embed and base plate mark drawn in the six sets has its row or its own detail (8027 BP3 is 3/S501). With a row hidden it reports EP12, EP4 and BP2. The garage's blank EP9-1 length (XX") was already found by `open_item_note`. Not read: 9358's base plate schedule, whose lines are not vector lines. 2.2 s on 3 Ops sheets, then cached.
- **10, done.** New check `stair_gap` (`workers/src/stairs.py`, text only), run by default for CE-09-01 and CE-09-02. 9358: 2, both real, asked by no bidder. AS1.2 notes the entry steps "CAST IN PLACE CONCRETE STEPS - SEE CIVIL", and no civil or structural sheet draws or names them. A3.5 gives stair C's landing as 9'-7" in section 4 ("16 RISERS @ 7"", which is 9'-4") and 9'-4" in section 3. The other five sets: 0. 8027's "CONCRETE STEPS" are a steel pan stair, and the garage's concrete stair is detailed at 7/S3003-1. 0.04 s a set. Not checked: whether a stair detail that exists matches the plan.
- **All ten closed (24 Dec 2026).** A free rescan of the six sets (no AI calls, OCR off) added 14 findings and removed none. Precision 87% to 89% (56 real of our trade, 15 real of another trade, 9 false, 3 unclear); bidder questions found 15 to 19 of 27.
- **11, done.** No new check: two existing ones now read retaining walls, and the elements run the wall checks by default. `schedule_blank_cell` also reads a schedule with its marks along the top (garage S3002-1): one size a mark leaves blank while it gives its others. `unscheduled_mark` accepts a "RETAINING WALL MARK" heading and knows RW marks. Silent on all six sets, and rightly: only two sets have new retaining walls, and both answer themselves (RW-1's stem is 8" with T/W and T/FTG on S1000-B; the Ops site wall's TF, TW and 10" stem are on S100). With one RW-1 size hidden, or its row renamed, each check names it. Tried and dropped: T/W minus T/FTG against the scheduled max retained height, which would be false on RW-1 (7'-0" of wall, about 3'-0" of fill), and "T/W given on one run and not another", also false there (three runs of one wall). Not covered: a wall drawn with no schedule and no sizes, as in Leland 008 and 009. All the checks one review of 3 sheets now runs: 1.8 to 4.8 s the first time, about 1.5 s after.
- **12, rejected.** Nothing to build it on, and the example does not hold. The garage's vault is the only concrete roof slab found in the six sets apart from its post-tensioned decks, and S1001-B gives it: "12" CONCRETE … VAULT ROOF SLAB, T/ SLAB = 97'-11"", with sections 3, 4 and 6/S3010-1 cut there. A rule reading the plans on S3010-1 would raise that false; one asking whether any plan names a roof slab fails on a plan titled LEVEL 12 that prints the slab without the word roof. Drains: only 9358's structural roof plans mark them (7, in the same bays as A1.3's 7), and that roof is CLT on glulam; none of the structural plans over concrete draws a drain or roof curb. The slab opening check was not linked: it cannot tell a metal deck from a slab. The precision verdict "Electrical Vault Roof Slab Thickness, Elevation, and Curb Width Missing" went from real to false: the check builder proposed it, the coordinator checked S1001-B and decided it. At most the curb wall width is missing.
- **13, done.** No new module: two existing checks see more, and both now cover CE-06-03 and CE-04-11. `missing_detail` (linked by default) also raises a note that names what it wants and points at a detail of something else, and reads the garage's sheet numbers and detail titles, which it could not before; `schedule_not_used` (already in every By element review) also reads a schedule that stands alone on its sheet. 9361-garage 3 new, all real: keynote "THICKENED STAIR FOOTING PER 5/S3002-1" on S1000-1/-A/-B points to a basement wall section (the stair footing is 5/S3003-1); S2000-1's "TRANSFER COLUMN/WALL, REFER TO 5/S2000-1" points to the barrier cable (transfer details are on S2001-1); TS20 is scheduled on S3003-1 and printed on no plan. 9502 1 new, real, not concrete (truss blocking on S802). The other four sets: 0 new. Tried and dropped: a note that shares no word with its detail (71 of 129 notes on the garage alone, nearly all right); "the architect sends a thickened edge to structural and structural never says thickened" (false on Parks: 13/S501 draws it without the word); "a detail names a thickening and prints no size" (false on Ops 11/S502: the plan gives the slab); a wall whose note calls for a thickened slab with none drawn (8027's note and 11/S201 answer it everywhere). Not covered: a width or depth no detail gives is left to the AI review.
- **14, covered by linking; unproven.** No tilt-up panel is in any of the six sets, and the public tilt-up sets a search named (Lee's Summit, Missouri and Austin city servers) are on hosts this network blocks, so no new check was written. Three existing checks now run by default for tilt-up panels, as they already do for bearing walls: `unscheduled_mark` (a panel mark with no row), `wall_layout_conflict` (a wall structure draws and the architect does not) and `wall_thickness_conflict` (plan against section). A mark missing from a PANEL schedule now answers for tilt-up panels, not for piles, which are also marked P-1. On the six sets the link adds no false finding: it repeats the three wall findings already judged real (Parks LOCKERS 103, Warner Park 2/S800 and 4/S802). No existing check reads panel elevations, so openings, reveals, joints, embeds, bracing and top-of-panel stay with the AI review. Unproven: that any of the three fires rightly on a real tilt-up set; only a drawing made in a test shows the panel mark.
- **15, done.** Covered by linking; two of the six elements were already answered and only needed the link on. (a) `element_value_conflict` now runs by default for the concrete mix schedule (strengths) and under-slab insulation; it hung on a question that starts unticked. (b) It also reads a mat foundation's strength and thickness (new, a few lines) and runs for CE-04-06; and a discipline that prints two pads, mats or insulations is now taken as having several, not only a sheet that does. (c) `missing_detail` runs with CE-01-07's first question ("does every referenced typical detail exist"). (d) Vaults and below-grade rooms run the basement wall checks (`wall_without_section`, `wall_layout_conflict`, `wall_thickness_conflict`). CE-07-09 needed nothing here: every review already runs `deferral_loop`, whose one real finding is Warner Park's ledge elevation; see item 19. All six sets: 0 new findings, none removed; a CE-01-07 or CE-05-06 review repeats wall, ledge and wrong-detail findings already judged real. Unproven on real drawings: no two strengths, pads or insulations disagree in the six sets (strengths are read on four of them, mats only on the garage, 60" and 84" in two zones), and the garage's vault sections send the wall thickness to the plan, so the wall checks have nothing to compare there. 1 to 2 s a review, 5 to 8 s the first time for the vault's wall checks on S1000-B + S3010-1 or on Warner Park's S200 + S800 + S802.
- **16, done.** No new module: `element_value_conflict` also reads the vapor retarder's thickness (mil), the granular base and a mud slab, and runs by default for CE-02-01, CE-02-02 and CE-02-04. A layer counts only with the slab on grade (or the layer next to it) named beside it, never a roof's retarder, a walk's or stoop's base, or a minimum; base and mud slab only between two disciplines. All six sets: 0 findings, and rightly: they agree. Ops prints 10 mil on seven architectural and three structural sheets; Warner Park (S200) and 9358 (S1.1A, S1.1B) 15 mil on 6" of base; 8027's architect 6" of fill. With Ops' structural sheets changed to 15 mil it names the pair. So the reading works on real sheets, but no real disagreement has been found. Parks prints only minimums, the garage only one value, and a mud slab is given a thickness once (8027 S201), so mud mats are unproven. The second half ("shown by one, contradicted by the other") was looked at by hand and dropped: 9358's S1.1A puts the slab straight on the retarder while A6.1's floor F31 has 2" of insulation above it, but F31 is the radiant-heat floor and the architect's floor types answer where; Ops S001 laps the retarder 6" and S101B to S101D 12", both minimums. Under 1 s a set.
- **17, rejected.** Nothing to build it on, and both rules tried fail on the drawings. Only the garage has a building expansion joint: at the two bridges to the Frances Street garage, called "EXPANSION JOINT WITH 2" MOVEMENT CAPABILITY" on S1002-1, S1002-A, S1003-1 and S3011-1, always 2". In the other five sets the words are an abbreviation, a legend line for wall joints, slab filler strips, sidewalks or a landscape detail. (a) "One joint, two widths": every sized joint in the six sets agrees or is a different thing (1/2" filler at columns and walls on 8027 S201 and garage S0001, 1/2" cladding joints on A2000-1 to A2005-1, a 12" site joint on 9358 C601), so a text rule cannot tell one joint from another without its place, and it would compare the garage's 2" bridge joint with its 1/2" filler. (b) "Structure calls a building joint and no architectural plan shows it": fires twice, both on the garage's bridges (A1002 and A1003 draw the bridge and never name a joint), but 16/S4001-1, cut there, draws the joint and its cover, and the product belongs in the specifications, so it would be answered from the set. No check was linked just to count the element.
- **18, done.** Built into an existing check, not as a joint check. What the six sets really get wrong about slab joints is a reference never filled in: 9358's joint note on S0.01, S1.1A and S1.1B says "SEE x/Sxxx FOR JOINT INFORMATION" (S8.00 holds two joint details). `open_item_note`, which every By element review already runs, now raises a pointer whose sheet was left blank, only after SEE, REFER TO or PER. New findings, all judged on the drawing: 9358 S0.01/S1.1A/S1.1B joint note (real), 9358 S0.02 masonry lintel schedule "SEE __/S___" (real), 9358 S8.10 "CAP PLATE. SEE ______" (real), 9361-garage S2010-1 shear wall footing dowels "REFER TO x/Sxxx" (real), 9361-garage L1.1 "6" CONCRETE, SEE X/CXXX" (real, landscape); the other four sets 0. First version also raised S2000-1's "REFER TO x/S3000-1 FOR COLUMN DOWELS"; dropped, because detail 7 on that sheet is plainly the one. Rejected: "saw cut depth, spacing or dowel size given two ways". Each set says each value once (saw cuts T/4 or an early-entry depth on 8027 S201, 9502 S800, 9358 S8.00, garage S3003-1; spacing as a table, 36 x thickness or a schedule; dowels in one detail), the two pairs that exist agree (9358: 2 to 3 ft per inch up to 12 ft on S1.1A, 36 x thickness on S8.00, both 12 ft for the 4" slab), and they are written in forms a text rule cannot compare. No joint symbol lacks its detail. CE-06-04 and CE-08-15 therefore still have no check of their own by default and are not counted as covered. No measurable added time (text already read).
- **19, done.** New small check `topping_conflict` (`workers/src/toppings.py`) for CE-08-17 and CE-11-07: a concrete topping the architect himself hands to structural, given another thickness than every one structure prints, or called gypsum where structure has only concrete. The thickness is read from the note or measured in the assembly drawing (the note's leader picks the layer, and the one dimension beside it must be true at a standard scale). Two findings over the six sets, both looked at and real: 9361-garage A0000-1, split slab assemblies B1010-01 and B1010-02 dimension "CONCRETE TOPPING, REFER TO STRUCTURAL" 4", and the framing plans call it 3 1/2" (8" at the bus lanes, where both agree); 9782-ops A308, "3" GYPCRETE TOPPING, SEE STRUCTURAL PLANS" at the storage mezzanine, against S002's "3" BONDED CONCRETE TOPPING" and S001's 4,000 psi. The other four sets: 0 (8027 prints a topping only on S102; 9358 and 9502 print no topping thickness on both sides). Under 1 s a set. Ledges (CE-07-09): nothing new built and nothing linked. Warner Park's ledge elevation is already found by `deferral_loop`, which every By element review runs; Ops prints its ledge heights as tags on the plan, the garage says "T/LEDGE = 4'-8" BELOW T/WALL" on S1000-A and S1000-B and its details send the reader there, so no other set has a ledge with none or two.
- **20, rejected.** Nothing to build it on, and both rules tried fail on the drawings. No set has a concrete parapet: 8027's are framed with a metal cap, 9358's are metal panel on framing, 9502 and Ops only mention parapets in a masonry bond beam note, the garage only in its wind and masonry notes. No sheet of any set prints a top-of-parapet elevation. (a) "Top of parapet, coping, wall or roof marked at two heights", by letting `level_elevation_conflict` read those names: 0 findings, and the only two names both disciplines print are the low eaves of Ops' metal building, which agree (114'-8" and 126'-8"). It was not kept as a silent check either, because it is not sound: a parapet's height changes from one part of a building to the next, the reason that check already leaves ROOF out, so two sheets of two parts would read as a conflict. (b) "Structure hands an upturn to the architect and no architectural sheet names it": fires once, on the garage's curb walls under masonry (S3002-1 "T/ CURB WALL, REFER TO ARCH", S4001-1 detail 14), and is false: A5104-1 and A5105-1 draw those curbs without calling them curb walls, one dimensioned 2'-0" (A4/A5104-1). Parapets stay with the AI review; CE-07-08 has no check of its own.
- **21, done.** No new module: `missing_detail` joined `SHEET_CODE_CHECKS`, so every By element review runs it, on findings that touch a structural sheet. Run over 28 stored reviews it adds the garage's thickened stair footing (four reviews) and 9502's truss blocking (five; real, but light gauge framing), nothing false. 0.1 s a review once the sheets' map is stored, 4 s the first time. The map is read in these reviews anyway.
- **22, done.** New check `concrete_item_no_detail` (`workers/src/no_detail.py`, text). Four findings over the eight sets, all looked at and real, none asked by a bidder: 9358 equipment pads (M301 and P501 send the pad details to the architect, AS1.1 back to "MEP and civil", no sheet gives a thickness) and generator pad (E002 gives only its top); 8027 equipment pads (M000 note 16 gives the 6" past the equipment and no thickness); 9782 Parks bollards (A101 places 4" and 8" ones at the doors, no footing on any sheet). Silent where answered: Ops 19/S501, 9358 AS1.5 and E501, 8027 E050 and L201, pier A-202, tower S-511, garage S4001-1. A transformer pad was tried and dropped: it is the utility's standard. Limits: the specifications may size these, and 9782 Parks' civil sheets are not in the test set.
- **23, done.** New check `datum_conflict` (`workers/src/datums.py`, text). One finding over the eight sets, real: 9502 P201 prints "ARCHITECTURAL FFE: 0.00' / CIVIL FFE: 862.00'" where A100 and A101 say 100'-0" = 862.00' and P201's own drain (97.61' = 859.61') agrees with them. Structural from zero beside architectural from 100 is a convention, so only one SHEET mixing the two counts; several buildings on a site have several floors, so more than two values say nothing.
- **Left without a check of their own (30 of 120).** They run the six sheet checks. Looked at in this pass with nothing in the eight sets to build on: fire ratings against thickness, floor flatness (one value a set), waterstops, foundation drains, ramp slopes, thrust blocks, duct banks, culverts, balconies, light pole and paving thicknesses.

**Bidder questions still missed, second pass (25 Dec 2026).** Three more found by code, each from the drawings of its own question and silent
on the other seven sets: `trench_drain_missing` (9782 Ops Q11, after adding the public plumbing exhibit F to the set; item 7 was rejected for
want of those sheets), `floor_finish_conflict` (9782 Ops Q21) and `existing_wall_new_footing` (9502 Q33). Side fixes: "P101B1" now reads as a
sheet number, reading the grid of a dense plumbing sheet no longer takes minutes, and a sheet drawn at another size than its title block says
is not called a grid naming conflict. navy-tower q25 had been counted found by ANY finding about A-424's stairs; its key now also asks for the callout, so it counts only
when that is what is asked. 9502 q13 (box curb): its stored rejection is one the later "might be on sheets not shown" rule re-checks, so
only a new paid run can tell. Looked at and left to the AI review: 9358 q6 (steel posts on a timber deck, not concrete; "SEE STRUCTURAL with
words structure never prints" gives 32 notes, nearly all right), 9361 q8, q30 and q33 (a roof plan, the extent of a cut and a later phase's slab
edge detail that nobody drew: no drawn thing to compare), navy-tower q30 and q31 (CMU in A-522's details, none on S-114/S-314: nothing printed
ties a detail to the place on the structural plan) and q53 (a lintel nobody mentions).

**Both callout questions, paid again the same day (runs 48263be6 and f04e35ce, $0.36).** Each was noticed by the first step and dropped by a rule,
and both rules are fixed (`unclaimed_absences`, `called_elsewhere`). Replayed free from the saved answers, both questions are now kept, low; the
curb replay answers for the verifier with the first curb run's real rejection, since it was never asked. Over 22 stored reviews the first rule adds
that one question and nothing else. Not counted in the scorecard until a run finds them.

## Test sets

City of Madison public bid drawings, `https://www.cityofmadison.com/business/pw/contracts/documents/<file>`. Title-block
box is relX, relY, relW, relH. Read with `OCR_ENGINE=off` or the free local engine, never `google`.

| Set | Files | Box |
|---|---|---|
| 8027 | `8027 Bid Document Drawing Set.pdf` | .935 .935 .064 .06 |
| 9358 | `9358 Exhibit-A Bartillon Shelter Drawings 3-1-2024 updated.pdf` | .875 .895 .1 .06 |
| 9502 | `9502 Exhibit A - Volume 1 Drawings.pdf`, `9502 Exhibit B - Volume 2 Drawings.pdf` | .885 .885 .1 .06 |
| 9782-ops | `9782_Exhibit D - Structural (S) Series Sheets- Ops Building.pdf`, `9782_Exhibit E - Architectural, Interiors and Equipment.pdf`, `9782_Exhibit F - Plumbing (P) Series Sheets - Ops Building.pdf` | .93 .955 .069 .04 |
| 9782-parks | `9782_Exhibit J - Parks Building - All Sheets (See Exhibit B for Civil).pdf` | .93 .955 .069 .04 |
| 9361-garage | `9361 Exhibit-A Drawings Volume 1 dated 10_2_2023.pdf` | .905 .88 .09 .11 |

Navy sets: public federal solicitation files, `https://imlive.s3.amazonaws.com/Federal%20Government/<folder>/<file>`, every sheet marked UNCLASSIFIED.
Found and scanned 25 Dec 2026; no check was built or tuned on them, so they show how the checks do on new drawings: 8 findings, all false.

| Set | Folder | Files | Box |
|---|---|---|---|
| navy-tower | `ID196175651026759081285435638529152135244` | `1596300dwg15of29_Architectural.pdf`, `1596300dwg16of29_Architectural.pdf`, `1596300dwg14of29_Structural.pdf`; bidder questions in `Amendment%200003.pdf`, `Amendment%200005.pdf` | .918 .94 .066 .03 |
| navy-pier | `ID339311631294575036508388223381846014544` | `1614696dwg15of22_ARCH-BUILD.pdf`, `1614696dwg16of22_STRUCT-BUILD.pdf`; questions in `Amendment%200006.pdf` | .918 .94 .066 .03 |

What they showed, all fixed with general rules (since then they are no longer unseen drawings):

- A legend's sample symbols (`TOF XX'-XX"`) read as blank values: 6 false findings.
- One schedule per building: L5 is on A-612's louver schedule, but the check read another one. A wind zone (D5) read as a door.
- navy-pier numbers its structural sheets AS001 to AS504: 21 sheets with no number or discipline. AD (demolition) and AI (interiors) sheets had the same hole.
- S-110 draws masonry wall W3 seven times and its schedule lists only W1 and W2 (hidden by the architect's window marks W3).
- Bidder question 23: S-120 prints a footing top of 100'-0", the same as its slab (`footing_tops.py`).

26 Dec 2026: q30, q31 and q53 are now found, and 9361 a1-q8 and a2-q30 (`parapets.py`, `wide_openings.py`, `roof_plans.py`,
`section_extents.py`): 30 of 32 findable bidder questions. Two are left to the AI review, no general rule was found: 9358-a2-q6
(steel posts, answered by a keynote on A1.2A; 32 similar notes are nearly all right) and 9361-a2-q33 (a later phase's wall on slab
that no sheet draws). Every hit was built from these same questions, so the score says nothing about a new set.

Missed before those checks: navy-tower q25 (stair details not referenced), q30 and q31 (CMU drawn on A sheets, not on S), q53 (no brick lintel).

Paid test on those four (25 Dec, Sonnet 5.6 batch, 3 By element reviews, $0.62): 0 of 4 found, 6 findings, 1 real (A-424 riser
counts against the 7" typical on A-541). Discovery DID write q25 ("No callout on A-424 to the A-541 pan stair details") and the
question ended "no issue"; `rfi_review._NO_CALLOUT` now sends that observation to verification. Over the stored reviews it matches three
bidder questions (q25, 9358 Q5, 9502 Q13) and nothing else. Re-run of the stairs review ($0.18): discovery did not
mention the missing callout this time, so the rule never ran and q25 is still missed; it raised A-543's stair pans with no fill thickness (real) instead. The code
hint now built (`detail_use_aids`) tells every stairs review that A2, A4 and C3/A-541 are called out on A-403 and never on A-424; in the paid run with it ($0.17)
the missing callout was recorded and sent to verification, which rejected it: "called out on A-403, so the details are not orphaned". So q25 is
still missed, one step later: a callout on ANOTHER sheet does not say which detail applies on the picked one. 0 findings of 3 proposed. Fixed
(`called_elsewhere`): replaying that run's saved replies now files q25 as a LOW finding; the other two rejections stand. Wall W3 had been hidden twice in the block
wall review: as rebar (the schedule is named "Masonry Wall Reinforcing Schedule") and as another element's mark. Both fixed.

## Unseen sets, first run (26 Dec 2026)

Three public sets no check had ever read, scanned with the code as it stood (no AI, OCR off), every finding judged against the drawings before any change:

| Set | Sheets | Findings | Real | Real, other trade | False |
|---|---|---|---|---|---|
| Madison 8981, Metro Transit Phase 3A (bus garage renovation) | 119 (Vol. 1) | 14 | 7 | 0 | 7 |
| Madison 9610, Imagination Center (new library) | 168 | 13 | 2 | 9 | 2 |
| River Bend housing, Litchfield CT (Addendum 1 structural sheets) | 11 | 2 | 0 | 0 | 2 |
| **All** | 298 | 29 | 9 | 9 | 11 |

**62% real on drawings never seen, against 82% on the eight sets the checks were built on.** Every drawing-reading check stayed silent: no false finding came from one, and none found anything. Bidder questions the drawings could answer: 0 of 2 (8981: the dock wall's top elevations on S-101A; the insulation of slab SLB06 against 15/S-501). Two of the real findings are things the engineer corrected himself in Addendum 3 (S-521 on S-131A; the roof unit loads printed ???LBS).

Changed afterwards, each a general rule that alters no finding of the eight older sets:

- A legend's sample length ("NOTED THUS [XX'-XX"]", "INDICATES ...", "SUBSCRIPT (XX")", bare XX" on a sheet with a legend) and "TBD" over "= TO BE DETERMINED" are not open items.
- "SHEET I-100'S" names a family of sheets; a row number over a tag ("5" over "FS-110") is no callout unless the set has that letter; a dotted number in a letter the set never dots ("[F/P-0.25]W/30") is no sheet.
- `SD`, `MD`, `PD`, `ED` (demolition) and `Q`, `QD` (equipment) are sheet prefixes: 27 of 8981's 119 sheets had no number.
- `footing_removal_narrow` read every demolition sheet again for every foundation plan: over 10 minutes on 8981 and not done, 30 s now, same Parks finding.
- New check `schedule_missing` (`workers/src/missing_schedules.py`, a sheet check): a structural detail leaves a size to a schedule the set does not have. 8981: 2, both real (S-541 "SEE COLUMN SCHEDULE" eleven times; the strip footing schedule the engineer added by Addendum 2). 0 on the other ten sets.

After them: 19 findings, none false. That number is not an unseen result any more; the next honest one needs another new set.

Sources: `https://www.cityofmadison.com/business/pw/contracts/docAndSpecs.cfm?ContractNumber=8981` (and 9610). Title-block boxes: 8981 `.925,.945,.065,.033`; 9610 `.905,.947,.08,.037`; River Bend `.895,.925,.065,.05`. 8981's Vol. 2 (mechanical, electrical, plumbing) was not read.

## Unseen sets, second run (26 Dec 2026)

Two more public Madison sets, same rules: the code as committed after the first run, no AI, OCR off, judged before any change.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| 9289, Unit Well 19 treatment addition (new CIP tank and addition) | 95 | 9 | 2 | 2 | 0 | 5 |
| 8595, Madison Public Market (renovation) | 237 | 22 | 3 | 8 | 1 | 10 |
| **Both** | 332 | 31 | 5 | 10 | 1 | 15 |
| **All five unseen sets** | 630 | 60 | 14 | 19 | 1 | 26 |

**50% real on these two, 56% over the five unseen sets** (unclear left out). 8595's one site-concrete question the drawings could answer (seat wall top elevations on L200) was missed. 9289 published no questions, but its engineer re-issued the structural sheets by Addendum 3; of the eight corrections listed before the scan, the first run found one (details 5/S302 and 7/S302, a sheet that does not exist).

8595 could not be uploaded at all: one picture on EL102 with a colour space MuPDF cannot read stopped the whole document, on every retry, with "cannot pickle 'SwigPyObject' object" as the only message. Such a picture no longer stops its page, and an error in a page process now reaches the log in its own words.

Changed afterwards, each a general rule; the text checks' findings on the 11 earlier sets are identical before and after:

- Sheet numbers: a trade's own detail and general sheets (`DS501` FOUNDATION DETAILS, `GS002` GENERAL STRUCTURAL NOTES) are that trade's, `D101` is demolition, any other unknown pair takes its first letter (`AR000`, `EL121N`). 40 of 9289's 95 sheets had no number and its five foundation, framing and steel detail sheets were filed as electrical; 7 of 8595's demolition sheets were filed as structural.
- `(E) SF4.3` is an existing footing, `EX GENERATOR PAD` an existing pad, `TO BE DETERMINED BY GEOTECH ENGINEER` not the designer's question.
- `REFER TO M200 SHEETS` is a run of sheets; `-AR-T3-UNV-` one field of a catalogue number; TBD in one column with "To Be Determined" in another is an abbreviation list.
- A schedule on a general sheet is used by any trade's plans; a door tagged on a sheet of no known kind (elevations beside an enlarged plan) is not missing; a schedule's ruled row is not a foundation wall; a note stored bottom up is read top down.
- New marker: `<varies>` on a structural sheet, which Revit prints in place of a value (two on 9289, both real, one of them corrected by Addendum 3). Now 2 of the 8 corrections.
- A text layer with hardly a letter in it (8595's cover sheet, a coded font) counts as no text layer, so OCR reads its sheet index. 1 such page in 1,736.

After them: 9289 gives 6 findings, all real; 8595 gives 13, one false and one unclear. Not an unseen result any more.

Still missed on 9289: stepped footing elevations, the wrong detail for matching the existing footing (4/DS502 is a wall joint; the right one is titled only "SECTION"), `MATCH TFE` on DS502 against `MATCH BOT FTG ELEV` on S101. Both of its facilities number their sheets S101, S301, E301, and the reader does not tell 01 S101 from 02 S101.

**New check from this set: `wall_top_missing`** (`workers/src/wall_tops.py`), for 8595's missed bidder question. L500 sends the top of wall to the grading plan, L100 calls out four such walls, and L200 prints two TW elevations; Addendum 4 added the rest. It counts, it does not match wall to elevation, so one wall with two tops can hide a wall with none. It raises that one finding over all 13 local sets, and only 8595 has the wording it needs, so its precision elsewhere is unmeasured. Run by CE-04-12, CE-10-07 and CE-10-08.

Foundation walls were tried and dropped (do not rebuild): "a wall run on a foundation plan with no T/W beside it" marked 3 of 15 long walls on 9502 S200 and half or more of them on 9610 S100, 9361 S1000-A/B, 9358 S1.1A/B and 9782 S101A/B. Those looked at were answered: the top holds round the corner, is printed at doors only with ledges elsewhere, or comes from a general note. So was "a structural detail says T/WALL SEE PLAN and the plan prints none": every plan here prints tops or a general note.

Sources: `https://www.cityofmadison.com/business/pw/contracts/docAndSpecs.cfm?ContractNumber=9289` (and 8595). Title-block boxes: 9289 `.92,.953,.07,.042`; 8595 `.9,.925,.095,.06`.

## Unseen sets, third run (26 Dec 2026)

Same rules: the code as committed after the second run, no AI, OCR off, judged before any change.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| 9086, Metro Transit Hanson Rd bus facility (remodel) | 160 | 7 | 2 | 1 | 0 | 4 |
| 8587, Tenney Park beach shelter (small new building) | 25 | 0 | 0 | 0 | 0 | 0 |
| **All seven unseen sets** | 815 | 67 | 16 | 20 | 1 | 30 |

**43% real on 9086, 55% over the seven unseen sets.** 9086's real ones: S801 sends the thickened slab at the helical piles to 4/S401, a sheet that does not exist; both foundation plans say "SEE x/Sxxx FOR JOINT INFORMATION"; 12/P300 is not on P300. Its one concrete question the drawings could answer (what the retaining walls are built of) was missed. 8587 was silent; its two structural sheets were read by eye and the one disagreement seen is rebar (S100 bars top and bottom, S101 bottom only), which is out of scope.

Changed afterwards; the text checks' findings on the 13 earlier sets are identical before and after:

- `unmarked_element` learned its "mark" from the sheet numbers in section symbols (S800, S801): marks that are all sheet numbers of the set teach nothing.
- `SET @ 0.5 GPM` is a balancing valve's setting, never the rating of the tag beside it. A cable run TO a light pole calls for no pole base.
- `element_value_conflict` also reads what a site retaining wall is built of: a sheet that says CONCRETE RETAINING WALL and sends the reader to civil / landscape, against another discipline's MODULAR / SEGMENTAL / BLOCK retaining wall. It is bidder question 14, its only finding over the 15 local sets, so its precision elsewhere is unmeasured. Run by CE-04-12 and CE-10-07.

After them 9086 gives 4 findings, all real. Not an unseen result any more.

Not read there: the 42 electrical sheets are pictures and the civil notes are drawn as lines (OCR was off); the grid bubbles on the S sheets are diamonds, which the grid reader did not know then. One survey sheet held table detection for 169 s before its 5 s budget could stop it.

**Diamond grids, read since (same day).** `grid._diamond_bubbles` reads S100, S101, S102 and S801 (four 45-degree strokes round one label), and `STYLED_LABEL` takes a star (`1*`, `B.5*`: one building's lines, never the other's `1`), which also gives 9086's architectural and MEP plans of the starred building a grid. Diamonds are also wall, window and note tags on about 30 other sheets of the 15 sets, so a row counts only when its names run in order and most of its diamonds have a line running 3 widths or more across the row (grids run 7 to 45, a wall tag's leader 0.8 to 1.6): no other sheet of the 15 sets gains a grid. It gave 9086 one new finding, real: line 13 to 11 is 84'-0" on A101 / A111 and 83'-8" on S101 / S102 (S101 prints 58'-8" to line 11.5). `grid_spacing` now files such a pair of pairs as ONE finding.

Sources: `https://www.cityofmadison.com/business/pw/contracts/docAndSpecs.cfm?ContractNumber=9086` (and 8587). Title-block boxes: 9086 `.86,.89,.125,.1`; 8587 `.9,.885,.085,.072`.

## Unseen sets, fourth run (26 Dec 2026)

Same rules: the code as committed after the diamond grids, no AI, OCR off, judged before any change.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| 7662, Pinney Library (interior fit-out in a new building, one patio) | 98 | 9 | 0 | 3 | 1 | 5 |
| **All eight unseen sets** | 913 | 76 | 16 | 23 | 2 | 35 |

**38% real on 7662, 53% over the eight unseen sets** (unclear left out). It has two structural sheets and one concrete question, about the fill's specification, which the drawings cannot answer. S000, S100, A320 and A321 were read by eye against each other: slab, curb, fence post footings and slab heights agree. One concrete gap by eye that no check looks for: 13/A312 pours a concrete infill in the existing hollow-core floor with "REINFORCING AND ANCHORAGE INTO EXISTING STRUCTURE AS REQUIRED", and no structural sheet details it.

Changed afterwards; the text checks' findings on the 15 earlier sets are identical before and after:

- A level head whose height is printed above its name is not read (the line below was a ceiling height or a dimension). On the earlier sets it reads fewer level heads (9782 Ops 46 to 34, 8595 84 to 39, most of the latter misreads).
- An open item whose note carries on under the marker ("TO BE DETERMINED BY" over "ARCHITECT IN THE FIELD") is read with that line.
- "TITUS" then "TBD" is a diffuser model.
- `AG001` is an architectural sheet: the four AG sheets had no number and were filed as civil.
- A flat line beside a "BL-1" label divided by zero, and the sheet was stored as having no grid: here A101, the main floor plan, and A141. `FACTS_VERSION` 10 reads those sheets again.

After them: 4 findings, 3 real for other trades and 1 unclear. Not an unseen result any more.

Source: `https://www.cityofmadison.com/business/pw/contracts/docAndSpecs.cfm?ContractNumber=7662`. Title-block box `.932,.947,.063,.047`.

## Unseen sets, fifth run (26 Dec 2026)

Looked for sets with more concrete. Same rules: the code as committed after the fourth run, no AI, OCR off, judged before any change.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| 7952, Judge Doyle Square underground garage (five levels, cast in place, 46 structural sheets) | 247 | 14 | 1 | 0 | 0 | 13 |
| 7528, Nakoosa Trail Fleet, Fire and Radio Shop (footings, precast walls, lift pits) | 367 | 26 | 7 | 8 | 1 | 10 |
| **All ten unseen sets** | 1,527 | 116 | 24 | 31 | 3 | 58 |

**7% real on 7952, 60% on 7528, 49% over the ten unseen sets** (unclear left out). A big concrete set was the hardest one yet: almost all its false findings came from things no earlier set does (details numbered in rows like a grid, a column schedule split over five sheets, a foundation plan left out of the PDF).

Real and concrete or architectural: 10/S-204.0 on S-101.0, a detail that does not exist (7952); on 7528 the concrete pier schedule's two remarks never filled in ("1. SEE DETAIL ____", "4. SEE DETAIL ??/S-501"), S-551's "LOADS INDICATED ON S-002" with no S-002, the site signage sheet AS-005, and three wire mesh gates in the door schedule that no plan tags.

Changed afterwards; the text checks' findings on the 16 earlier sets are identical before and after:

- Grid reading: the white mask drawn behind a bubble's label (a box and its diagonal) was taken for a leader and moved line 10 of 7952 by 1'-9". A leader must lead away from its bubble. It also corrects line 8 on three garage (9361) sheets and lines D and N on two 9610 sheets.
- Whole numbers on both axes are detail numbers, not a grid.
- A 3-digit number with a letter over a sheet number (208V over E-501) is no detail.
- A sheet X.0 that was split into X.1, X.2 … is not missing. "T-600 SERIES" anywhere speaks for every "T-600".
- `schedule_not_used` says nothing when the sheet index lists a sheet of that discipline that was not uploaded (as `schedule_missing` already did).
- A length's symbol ("L1, L2 = LENGTH OF SPANS") is no lintel; L16-30R is a receptacle, no luminaire.
- "DESIGNATED AS B(-X'-X\")" is a naming rule, and Revit's blank bar text beside a column not in contract is not an open item.
- A pad sized from approved shop drawings is the supplier's.
- A flow printed on a pipe is not the drain's beside it. "DESTRATIFICATION FAN (DF) SCHEDULE" defines DF.
- `trench_drain_missing` reads FLATWORK plans, accepts a trench drawn just past the last grid line it could read, and skips a shower's linear drain.
- `wall_thickness_conflict` skips a dimension row marked NTS.
- Sheets PA-, QG- and QS- are read (36 sheets had no number).
- `wall_layout_conflict` keeps each sheet's walls for the run: on 7528 it laid 57 architectural plans under 11 structural ones and read them again each time (minutes, now under one).

After them: 7952 has 1 finding, real; 7528 has 19, 18 real (10 for other trades) and 1 unclear. Not an unseen result any more.

New: `concrete_item_no_detail` also reads a "THICKENED … SLAB, SEE STRUCTURAL" that no structural sheet draws (7528 A-521, under a steel stair). It fires once over the 18 sets.

7528's bidder questions: eight about concrete or masonry, five of them findable from the drawings, none found on the first try (four since, below). A thickened slab edge the architect draws and 5/S-511 does not (Add. 4 Q3), an empty wall tag on A-104 (Add. 3 Q8), and three about notes on the fire test pit and the floor joint along grid 17.

Sources: `https://www.cityofmadison.com/business/pw/contracts/docAndSpecs.cfm?ContractNumber=8290` (7952's set, "FOR REFERENCE ONLY") and `...ContractNumber=7528`. Title-block boxes `.925,.945,.07,.04` and `.895,.93,.1,.052`.

## The questions missed on 7528 (26 Dec 2026)

Four of the five, each by a new check. Each fires once over the 17 sets, on the bidders' own question, so its precision on new drawings is unmeasured.

| Question | Check | What it reads |
|---|---|---|
| Add. 3 Q8, empty wall tag on A-104 | `empty_tag` | Learns the shapes a plan uses for tags (the white mask a CAD export draws, 8+ with a label inside), and raises one with its outline drawn and nothing in it. It learns a tag shape on about 420 of 610 plans in 16 of the 17 sets and raises only this one |
| Add. 3 Q38, must the contractor design the fire test pit | `design_delegated_drawn` | A note leaving a concrete item's design to the contractor, with a thickness and bars in the same detail |
| Add. 3 Q34, fill under that pit | `pit_base_missing` | A pit, tank or vault detailed on an architect's or civil sheet with thickness and bars, no word about what is under it, and no mention on a structural sheet |
| Add. 3 Q44, the expansion joint at grid 17 in the floor | `expansion_joint_no_floor` | A wall joint detail titled at a grid line, with no floor or slab joint detail and no structural mention. Not item 17's rejected comparison of joint widths |

Linked to CE-07-03, -06, -11 (tags), CE-05-05 (pit) and CE-01-06 (joint).

Not built: Add. 4 Q3, the thickened slab edge at the precast walls. No sheet says it in words. A-310 to A-313 draw it as an outline in wall sections at 1/2" and 5/S-511 is NO SCALE, so the code would have to tell a thickened edge from the footing, curb and insulation lines round it. The answer was "not required".

Left out while building: navy-pier AS501 leaves a pile build-up's reinforcing to the contractor and draws spirals. The nearest bars in words belonged to another detail, so the check asks for a thickness beside the bars.

## Unseen sets, sixth run (26 Dec 2026)

Same rules: the code as committed with the four checks above, no AI, OCR off, judged before any change.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| 9740, Unit Well 12 (block pump house, hollow core roof, 8 structural drawing sheets) | 84 | 2 | 0 | 0 | 0 | 2 |
| **All eleven unseen sets** | 1,611 | 118 | 24 | 31 | 3 | 60 |

**48% over the eleven unseen sets** (unclear left out). A small, plain building: no concrete check raised anything false, and the four checks of 26 December raised nothing. Both false findings were door contacts (DC-5, DC-6) "not identified" although E502 names them. Reading the sheets by eye found three real problems the code had missed. All three are read now:

- **An earlier sheet numbering left in the notes** (`rfi_checks.old_numbering`, part of `dangling_reference`): S101 and S102 send the reader to A/DS1, F/DS2, D/DS3, "SHEET S1 FOR FOOTING SCHEDULE" and "LINTEL SCHEDULE ON SHEET S3" in a set numbered S101 to S503; the architect's say DA4. One finding for the set, when a pointer word leads to three or more different numbers shorter than that discipline's sheets. Fires once over 18 sets; no other set has more than two such numbers (a series name, another project's sheet).
- **Block wall finish** (`element_value_conflict`): S102 note 11 calls for glazed block, A101 note 2 for burnished. Structural and architectural sheets only, and silent when one of them prints two finishes. Fires once over 18 sets. Linked to CE-07-06 and CE-07-11.
- **"SEE DETAIL #/DS#"** (S502) is a reference never filled in (`open_item_note`).

Also: a row "DC-5 DOOR CONTACT" names its tag, and a sample callout ("S101" over "SIM") beside a sheet index is no longer read as that sheet's title. The text checks' findings on the 17 earlier sets are identical before and after.

The two addenda hold no bidder questions, so the bidder question score does not change. Eleven sheets have no text (nine of the water tank, P002, P503) and were not read with OCR off. Looked at and not used: 9342 (scanned, half size), 9318 and 9174 (site work), 8213 (interior remodel, structural sheets are pictures), 9329 (no buildings).

Source: `https://www.cityofmadison.com/business/pw/contracts/docAndSpecs.cfm?ContractNumber=9740`. Title-block box `.918,.87,.08,.125`.

## Unseen sets, seventh run (28 Dec 2026)

A bigger set with much more concrete: a new hospital wing on pile caps, grade beams and concrete stem walls. Same rules: the code as committed, no AI, OCR off, judged before any change.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| VA-SCI, Spinal Cord Injury and CLC hospital, VA San Diego (architectural and structural volumes) | 383 | 66 | 2 | 1 | 0 | 63 |
| **All twelve unseen sets** | 1,994 | 184 | 26 | 32 | 3 | 123 |

**5% real on this set, 32% over the twelve unseen sets** (unclear left out). The worst first try yet, but 52 of the 63 false findings came from two drawing habits no earlier set has:

- 37 `missing_detail`: "21B/AE644" is the lettered view "B. DOOR HEAD" of detail 21. AE644's three door details alone gave 28.
- 15 `column_mismatch`: the building is turned on the sheet, so its columns are filled polygons and not boxes, and the plans said each other's columns were missing.

Real on the first try: `XX" THICK CONCRETE WALL` on SJ401, sheet G100 (the fireproofing note's code analysis) which does not exist, and 22/AE712.

Changed afterwards; the text checks' findings on the 18 earlier sets are identical before and after:

- A lettered view of a titled detail is not missing. A detail number stored in two pieces ("1", "9") is one number. A number followed by SF is a room area.
- `column_mismatch` counts a filled polygon as a drawn column, and raises only a box of a size that some lined-up column has (door frames and wall panels hold stipple too).
- `pier_off_grid` needs the grid line really drawn, straight, beside the pier.
- An element marked with a longer tag ("B6C1" beside B6) has a mark. This also ends the false finding on 9782 Ops S202.
- "SEE SCHED 1/SJ301" in a legend is not an untagged pile cap. R-8 is insulation. "TO BE DETERMINED AT THE GREATER OF" is a rule.
- "PER STRUC. SHEETS" over the next keynote's "D5" names no sheet, and a number printed in a title block (SP1) is in the set.
- `footing_removal_narrow` took hours on sheets with 200,000 lines; now about a minute for the set.

Found after it, all real:

- **A stacked callout in a set numbered with two letters** ("17" over "AE630"): seven sheets the drawings send the reader to and nobody issued (AE505B, AE509B, AE509C, AE512C, AE630, AE633A, AE709D). AE630 is a bidder's question (RFI 8417922), missed on the first try.
- **A pile cap tag with a dash for its pile length** (`tag_missing_length`): 76 PC tags print a length, three print "-" (SF101A, SF101B, SF101D). Structural plans only, one family of tags, 20 or more with a length and at most four without. Fires once over the 19 sets.

Still false: 66B/SJ411. The file holds a hidden second "6"; the sheet reads 6B.

The amendments answer about ten bidder questions on these volumes but publish only the changes, not the questions, so only AE630 joined the answer key.

Source: solicitation W912PL20R0004 on `imlive.s3.amazonaws.com`. The title-block step needs the AI reader or a box with the sheet number alone: AE, SF and SJ are not in the prefix table.

After the changes the set has 12 findings, 11 real. Over all 19 sets: 216 findings, 89% real; 37 of 42 findable bidder questions found. Not an unseen result any more.

## Unseen sets, eighth run (30 Dec 2026)

Two more public sets. Same rules: the code as committed, no AI, OCR off, judged before any change.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| Building 615 band hall, Fort Sam Houston (renovation: elevator, porticos, ramps; sheets 41-81 of 191) | 39 | 3 | 0 | 0 | 0 | 3 |
| Gatesville wastewater plant, Texas (concrete basins and pump stations; first 113 of 203 sheets) | 113 | 5 | 0 | 2 | 0 | 3 |
| **All fourteen unseen sets** | 2,146 | 192 | 26 | 34 | 3 | 129 |

**2 of 8 real, neither concrete; still 32% over the fourteen unseen sets** (unclear left out). Real: MI-04 and MK-01 send the reader to sheets C-18 and C-19, and the index stops at C-17.

Changed afterwards; the findings on the 19 earlier sets are identical before and after:

- **Sheet numbers with a letter pair the table lacks** (`SB-01`, `SF-02`, `MJ-03`), read when the box itself says DRAWING NO. or SHEET NO. and holds one such number. 42 of Gatesville's sheets had none, so findings said "page 42" and no reference to those sheets could be checked. It changes no sheet of the other sets.
- `wall_without_section` skips the drawing's frame and a wall line inside a section or elevation drawn on the plan's sheet.
- `twin_column_cap` wants the two fills alike in width and in height, not in area alone (a wall end and its pilaster).
- `wall_thickness_conflict` gives a dimension to a detail only when no other detail's title stands nearer to it sideways.
- "TO BE DETERMINED ON JOB SITE BY SOILS ENGINEER" is settled on site.
- With the numbers read, one note looked wrong and was not ("DOWEL FOOTING INTO EXISTING FOUNDATION" at 5/SZ-02 FLATWORK AT EXTERIOR DOORS): a detail whose own notes carry most of the note's words is the right one.

After them: band hall 0 findings, Gatesville 2, both real. Not an unseen result any more.

Neither set has bidder questions (Gatesville's four addenda ask none), so nothing here says what was MISSED. About 40 Gatesville sheets have no text layer and were not read. The band hall's column marks are drawn, not text, so its COLUMN SCHEDULE was not checked.

Sources: `https://matous-docs-files.s3.us-west-2.amazonaws.com/Stillhouse+Branch+Wastewater+Treatment+Facility+Improvements/GATESVILLE-WWTP-Plans+CONFORMED+SET.pdf`; solicitation W9126G-19-B-3286.

## Unseen sets, ninth run (30 Dec 2026): two sets whose bidders asked questions

Searched for sets that post both the original drawings and the bidders' questions. Same rules: the code as committed, no AI, OCR off, judged before any change; the addenda are the answer key only.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| Madison 9359, Country Grove Park Shelter (new shelter: foundation walls, block walls, slab) | 38 | 1 | 1 | 0 | 0 | 0 |
| Madison 8238, Metro Transit Phase 1 (bus wash addition on grade beams and helical piles) | 109 | 8 | 2 | 0 | 0 | 6 |
| **All sixteen unseen sets** | 2,293 | 201 | 29 | 34 | 3 | 135 |

**3 of 9 real, all three about structure; still 32% over the sixteen unseen sets** (unclear left out). Real: 2/A500 circles the canopy column with 2/A501, a detail A501 does not have; 8238's S-551 points at S-541, which is not in the set; its strip footing SF1.5 has no footing schedule anywhere.

**Bidder questions: the untouched code found 0 of the 2 the drawings could reveal.** Three more need the specifications, the soils report or the bid form.

- 9359 Q5, "structural says 100 ft, grading says 976": **now found** (`datum_conflict`, `floor_not_tied`). Over the 23 local sets it fires there and on 9358, whose civil sheets print FFE 866.50 while 19 building sheets measure from 100'-0"; both real.
- 8238 QB, "what are the existing floor thicknesses for demolition?": still missed. No check: most renovation sets leave an existing thickness to the field, so asking every time would be noise.

Changed afterwards:

- A sheet number written UPWARDS ("SEE 2 / A-101" along a match line) is no symbol with the grid bubble above it (four false findings on 8238). `MAP_VERSION` 5: stored maps are read again.
- "REFERENCE A-800 SHEETS" / "SHEET A-800'S" names a run of sheets, so "SEE SHEET A-800" beside it is no missing sheet.
- `wall_without_section`: a section marked TYP speaks for the other pieces of the same straight wall.
- `SL` sheets (site lighting) are electrical, not structural (9359, 8587).
- `pier_rings` compared every line of a sheet with every possible centre in plain Python: about 4 minutes on 8238's S-101 for each of two checks. Now arrays and one reading for both: 10 s, the same rings on every page compared.

Sources: `https://www.cityofmadison.com/business/pw/contracts/docAndSpecs.cfm?ContractNumber=9359` (and 8238). Title-block boxes: 9359 `.885,.883,.11,.085`; 8238 `.925,.945,.065,.033`.

## Unseen sets, tenth run (30 Dec 2026): a Texas school with 33 published bidder questions

Cooper ISD Elementary School Addition (a tornado shelter classroom wing: drilled piers, grade beams, concrete form walls, slab over a crawl space). The first set here from Texas and from another architect than the Madison and federal sets. Same rules.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| Cooper ISD Elementary School Addition | 105 | 7 | 0 | 0 | 0 | 7 |
| **All seventeen unseen sets** | 2,398 | 208 | 29 | 34 | 3 | 142 |

**0 of 7 real: 31% over the seventeen unseen sets** (unclear left out). It also kept quiet about five real missing sheets: the drawing list on G101 is titled "Index" and nothing more, so the app thought no list was uploaded.

**Bidder questions: the untouched code found 0 of the 2 the drawings could reveal.** Two more concrete ones need the soils report; the other 29 are about prices, equipment, finishes and specifications.

- Q13, "A100 wants lime stabilized subgrade under the walks, chemical injection elsewhere": **now found** (`element_value_conflict`, a new value: the soil treatment under sidewalks and flatwork; A100 against C104). It fires on no other local set. Linked to CE-10-01.
- Q25, "S101 gives only the shelter's 250 mph wind speed, what about the windows outside it?": still missed. Not a concrete question and the only set of its kind here, so no check was built on it.

Changed afterwards:

- A page titled "INDEX" with the sheet numbers on it is the drawing list. Now raised, all real: A113, A302, A303, A521 and M602 are pointed to and are not in the list (A302's partition types are on A301). A302 and A303 then drop out as interiors, being pointed to from interior elevations too. Over the other 23 sets nothing changes.
- "REF. A300S" is the A-300 sheets with the apostrophe left out; "1/A101" beside a blank sample "X/AXXX" is a symbols list.
- "ALL HEIGHTS ARE TO BE CONFIRMED WITH THE ARCHITECT PRIOR TO ROUGH-IN" is the installer's step, not an open item (four of the seven).
- LIGHT POLE and FLAG POLE in a list of symbols or abbreviations call for nothing (two of the seven).
- `grid.leader_target`: a leader starts toward its bubble's centre. The edge of the existing wall under bubble D9 was read as its leader, which moved the line 3'-9" and raised a spacing finding. Over the gridded sheets of the local sets it changes about 100 bubbles on 60 sheets; every one of the 36 looked at on the picture was a wrong move before.

Rescanned with these: 4 findings, all real (M602 is mechanical). All 24 local sets: 229 findings, 89% of the judged ones real; 39 of 46 findable bidder questions found.

Lake Myra County Park (Wake County, about 50 questions, three of them concrete) was looked at and left: its drawings need an account at planscope.com.

Source: `https://www.cooperisd.net/documents/810282`. Title-block box: `.925,.948,.065,.03`.

## Unseen sets, eleventh run (31 Dec 2026): six small sets from five other owners

Schools in North Carolina and Florida, a waste transfer station in Nebraska, a fire station in Iowa, a VA clinic in Arizona. Same rules: scanned with the untouched code first, no AI.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| Durham Elementary School C | 34 | 0 | 0 | 0 | 0 | 0 |
| Grand Island transfer station | 16 | 1 | 0 | 0 | 0 | 1 |
| State Center fire station | 12 | 5 | 0 | 0 | 0 | 5 |
| VA Tucson building 90 | 37 | 4 | 0 | 0 | 0 | 4 |
| Suwannee data and transportation building | 19 | 1 | 1 | 0 | 0 | 0 |
| Suwannee covered play structure | 10 | 0 | 0 | 0 | 0 | 0 |
| **All twenty-three unseen sets** | 2,526 | 219 | 30 | 34 | 3 | 152 |

**1 of 11 real: 30% over the twenty-three unseen sets** (unclear left out). The real one: 4/S-1.1 on the Suwannee building says "HAIRPIN AS PER 7/S-3.1", and S-3.1 stops at detail 6 (`missing_detail`; the hairpin is detail 6).

**No bidder question can be scored.** Durham, Grand Island and State Center are the drawings as re-issued WITH an addendum, so its answers are already in them; the others published no questions.

Changed afterwards:

- `pier_geometry.ring_centres`: most pieces at a ring's radius must run along it. A floor grating (Grand Island S202), gravel hatch and dashed square footings (State Center S101) had read as round piers. Cooper ISD S201 keeps its dashed drilled piers (59 rings of 65; the 3 dropped ones looked at were section markers). Not re-tested on Denver, whose drawings are not on this machine; its dashed ring is held by a test.
- An index that lists one discipline's sheets only (State Center S001: structural) says nothing about the others: M5.1 and P5.2 go to the notes. An index covering two or more disciplines works as before (it must: 9358's and 8595's real finds come from sets whose readable index is a consultant's).
- "TO BE DETERMINED DURING SPECIAL INSPECTIONS" is the inspector's; "EXISTING" over "FOOTING" is not a wall's label; a sheet that is only a furniture and equipment schedule is out of scope with the interiors (54 "TBD" models the VA buys itself).
- "90-AE-101" (building number, letter pair, sheet) is read as AE-101 without AI: 23 of the VA set's 37 sheets had no number.
- `section_cuts.existing_ends` finds the EXISTING labels' leader ends once a page, not once a wall: State Center S101 took minutes, now 27 s. Same findings on 8238, 9358, 9359 and 9502.

Rescanned with these: 1 finding, the real one. All 30 local sets: 229 findings, 89% of the judged ones real; 39 of 46 findable bidder questions found.

Seen by eye and missed by that run: Grand Island S201 and S202 note "EXTEND KEYWAY TO 7'-0" BELOW TOP OF FTG." at footing CF11-0C, whose schedule row says 7'-6". **Now found** (`mark_note_conflict`, `workers/src/mark_notes.py`): a note that names a mark and its element ("AT 'CF11-0C' FOOTING") against the same mark's own schedule entry, when the length stands between the same words in both. It fires once over the thirty local sets (1,075 places where a mark is printed with its element), on that keyway, so its precision on other sets is unmeasured. A note against a schedule's bare number column (a THICKNESS cell) is not read. Comparing any two notes with the same words and another number was tried first: 1,496 pairs over the local sets, nearly all noise. It does not change the unseen score above, since it was built after looking.

| Set | Source | Box |
|---|---|---|
| Durham | `https://files-backend.assets.thrillshare.com/documents/asset/uploaded_file/5035/Dps/98de7274-8aef-4790-bc59-5f02188acf18/RFP_179-2021-567-ELEMENTARY_SCHOOL_C_Addendum_.pdf` (drawing pages) | .922,.935,.066,.055 |
| Grand Island | `https://files-backend.assets.thrillshare.com/documents/asset/uploaded_file/5042/Cgi/5c1a6a77-51ec-4cf5-b870-14e79630ee12/Addendum__2_-_Transfer_Station_Facility_Improv.pdf` (drawing pages) | .925,.93,.06,.055 |
| State Center | `https://s3.amazonaws.com/media.cloversites.com/e1/e18e2132-470b-4cfb-bc00-5e37ec5a99eb/documents/2026-01-06_SCFD_-_Addendum_01.pdf` (drawing pages) | .955,.92,.035,.07 |
| VA Tucson | `https://imlive.s3.amazonaws.com/Federal%20Government/ID298266929965284747393018052834858277273/`, Attachments 5 and 11 | .875,.925,.04,.035 |
| Suwannee (both) | `files-backend.assets.thrillshare.com`, folder `4355/Scsd` | .945,.895,.042,.045 |

## Unseen sets, twelfth run (31 Dec 2026): five more sets from five other design teams

A school district house, a county park, a county renovation, a school addition and a VA nursing home. Same rules: scanned with the untouched code first, no AI.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| Ray-Pec Future's House (complete permit set) | 45 | 11 | 3 | 0 | 0 | 8 |
| Lake Myra County Park (Addendum 3 sheets) | 36 | 3 | 0 | 0 | 1 | 2 |
| Blue Ridge Road (Addendum 4 sheets) | 24 | 4 | 1 | 0 | 1 | 2 |
| Rockford Conklin school addition (Addenda 1 and 2 sheets) | 24 | 4 | 0 | 1 | 1 | 2 |
| VA Lexington nursing home, phase 2 | 60 | 14 | 0 | 0 | 0 | 14 |
| **All twenty-eight unseen sets** | 2,715 | 255 | 34 | 35 | 6 | 180 |

**5 of 33 judged findings real: 28% over the twenty-eight unseen sets** (unclear left out). Ten of the 28 false ones had one cause: VA Lexington prints the building's number, 204, over the sheet number in every title block, and that read as "detail 204".

The real ones: A501 (glass schedule), A502 (door details) and S104 (braced walls) are pointed to and exist nowhere in the Ray-Pec set or its index; Blue Ridge marks the second floor at 10'-9" on the architectural sheets and 10'-8" on S201; Rockford E112's third general note reads only "TBD".

**No bidder question on the drawings can be scored.** The three partial sets are the sheets as re-issued with an addendum. Rockford's Addendum 3 asks one concrete question (the precast panel's layers), and that is a drawing against the specification. The same addendum has the engineer adding drilled and epoxied dowels into the existing foundation on S101 and S102, which the earlier sheets lacked: **missed**, no check looks at how a new foundation joins an existing one.

Changed afterwards:

- `detail_map.missing_details`: a detail's own title bubble that names the sheet it is cut ON ("4" over "S1.2" on S1.3, called out there as 4/S1.3) is no pointer; one number over a sheet's own number on three or more sheets is the building's.
- `missing_schedules`: "SCHEDULE - SPREAD FOOTING" is a heading.
- `open_item_note`: not open are a colour named before TBD, the names on a job site sign, "XX\" x XX\"" in a symbols list, "T/F=XXX'-XX\"" beside TOP OF FOOTING in a legend, a value left to the truss designer, the terminals TBL and TBC. Now found: "REFER TO DETAIL XXXX", a number never typed in (Lake Myra S1.1, real).
- `unscheduled_mark`: "x F5" on a one-line diagram is a fault point, no light fixture.
- `concrete_item_no_detail`: "GENERATOR AND PAD … DETAILS PER DRAWING E.502" is an answer, and a note leaving the item to an electrical or mechanical set that is not in the project says nothing.
- `element_value_conflict`: a base under asphalt is not the slab's.

Rescanned with these: 11 findings, 6 of them real (one electrical), 3 unclear, 2 false. No finding on the thirty older sets changed. All 35 local sets: 241 findings, 88% of the judged ones real; still 39 of 46 findable bidder questions.

Not fixed: Lake Myra numbers its sheets by building ("PC-S102", "MF-S102", "ES-S102", "WS-S102") and all four are stored as S102.

| Set | Source | Box |
|---|---|---|
| Ray-Pec | `https://core-docs.s3.us-east-1.amazonaws.com/documents/asset/uploaded_file/2642/RPSD/4775830/RPSD_-_Futures_House_Permit_Set_07312024.pdf` | .935,.948,.045,.027 |
| Lake Myra | `https://s3.us-west-1.amazonaws.com/wakegov.com.if-us-west-1/s3fs-public/documents/2026-09/26-077%20Addendum%203.pdf`, pages 33-35, 44-64, 124-135 | .92,.94,.06,.036 |
| Blue Ridge | `https://s3.us-west-1.amazonaws.com/wakegov.com.if-us-west-1/s3fs-public/documents/2026-11/26-096%20Addendum%204.pdf`, pages 17-40 | .905,.895,.07,.047 |
| Rockford | `https://core-docs.s3.us-east-1.amazonaws.com/documents/asset/uploaded_file/4629/rps/`, `5454549/25-21_Addendum_One_COMPLETE.pdf` pages 19-29 and `5472076/25-21_Addendum_Two_COMPLETE.pdf` pages 34-46 (needs OCR) | .955,.949,.035,.022 |
| VA Lexington | `https://imlive.s3.amazonaws.com/Federal%20Government/ID69667425761550912918265972087336762030/`, Rev Drawings pp 1-28 and pp 29-60 | .932,.929,.056,.03 |

## Unseen sets, thirteenth run (31 Dec 2026): two complete new buildings

A school district office and an Army Corps visitor centre. Same rules: scanned with the untouched code first, no AI, OCR off.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| Solon school administration building (100% bid set) | 62 | 8 | 0 | 5 | 0 | 3 |
| Weldon Spring Interpretive Center (solicitation Amendment 2) | 162 | 1 | 0 | 0 | 0 | 1 |
| **All thirty unseen sets** | 2,939 | 264 | 34 | 40 | 6 | 184 |

**5 of 9 real, none of them concrete: 29% over the thirty unseen sets** (unclear left out). Neither project's bidder questions are public, so nothing can be scored against them. Weldon Spring is a well coordinated set: 13 sheet pairs' grids agree, every callout lands on its detail, civil's stair table answers the architect.

Seen by eye and missed by that run: Weldon Spring S-001 asks for 5,000 PSI "for all normal weight concrete" and 7/S-301 draws the equipment pad in 4000 PSI. **Now found** (`two_values.weaker_concrete`, part of `element_value_conflict`). It needs one structural note giving ALL concrete one strength, and another structural sheet printing a lower one; Weldon Spring is the only one of the 37 sets with such a note, so its precision elsewhere is unmeasured.

Not built: Weldon Spring's elevations mark TOF at -3'-0" while structure's footings (B/FTG -3'-6", 1'-0" thick) top out at -2'-6". Structure prints no top of footing there, so it has to be worked out, and only three of the 37 sets print TOF on an architectural sheet at all. Its wall sections also draw 2" of insulation down the stem wall that no structural section shows.

Changed afterwards:

- `concrete_item_no_detail`: survey symbols (SATELLITE DISH, BENCH MARK, SOIL BORINGS ...) mark a symbols list; a flagpole or monument sign one sheet calls EXISTING is the one another sheet only names; EXST is existing.
- `dangling_reference`: a sample callout under "TAG REFERENCES" is the legend's.
- `open_item_note`: "TO BE DETERMINED" over "BY GRADING AND CONSTRUCTION ACTIVITIES" says what decides it.

Rescanned with these: 6 findings, 1 real, 5 real other trade, none false. No finding on the 35 older sets changed. All 37 local sets: 248 findings, 89% of the judged ones real; still 39 of 46 findable bidder questions.

| Set | Source | Box |
|---|---|---|
| Solon | `https://files-backend.assets.thrillshare.com/documents/asset/uploaded_file/1213/Solon_Csd/c33b4247-cc3f-4955-81a5-68b37aa191e5/Administration-Building-Drawings.pdf` | .96,.968,.036,.026 |
| Weldon Spring | `https://imlive.s3.amazonaws.com/Federal%20Government/ID161322641101450995146043502936479201512/A02WISSCPlans_Part1.pdf` to `_Part8.pdf` | .925,.925,.055,.036 |

## Unseen sets, seventeenth run (1 Jan 2027): a new two-story school

Same rules: scanned with the untouched code first, no AI, OCR off. Plumbing, mechanical, electrical and technology sheets were left out.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| Jennie Dean Elementary School, Manassas, Virginia (all of Volume 1, and Volume 2's general and architectural sheets) | 283 | 25 | 2 | 6 | 0 | 17 |
| **All thirty-seven unseen sets** | 3,539 | 324 | 40 | 60 | 6 | 218 |

**8 of 25 real.** Over the thirty-seven unseen sets: 31%, or 30% counting Sioux Falls' nine grid findings once.

Real: S-321 sends the joist bridging details to S-521, which does not exist (they are on S-513); structural grid lines 10 and 11 are E3 and E2 on the architect's plan. No bidder asked either.

**Missed:**

- Bidder question 3.22 (and 4.79): C2/A-511, the 1'-4" screen wall, points to B5/A-511, the 1'-0" dumpster wall. C4/A-511 was meant.
- Bidder question 4.66: the mechanical yard is gravel on A-511 and C2.06, concrete on C2.01. The concrete is only a hatch.
- Bidder question 3.8: the yard's fence is 6' on C2.01 and 8' on A-511 (not a building element, so not in the question list).
- By eye: S-312, S-313, S-322, S-324, S-326 and S-327 send the reader to the 'MASONRY REINFORCING PLAN' ON SHEET S-106. It is on S-107, as S-301, S-302 and S-311 say. Comparing where the notes send one quoted title would find it; only three of the 44 sets quote titles this way, so it is not built.
- By eye: the transformer pad is 10' x 10' on A-511 and 7' x 7' on C5.03 (a utility's pad, left out by rule).

Changed afterwards:

- Drawing scale (`plan_match.scales_of`): a row of six or more different scales side by side is a set of ruler bars, not the sheet's scale. This set prints 13 along the foot of every sheet, and its 1/8" plans were measured at 1/32": piers and a missing wall that are not there, and most comparisons of two sheets skipped. Facts and grids are read again once (`FACTS_VERSION` 13, `GRID_CACHE_VERSION` 14).
- `unscheduled_mark`: where doors take their room's number (A101 to E119), a bare D108 on a plan is the room.
- `wall_without_section`: silent on a plan drawn in areas over several sheets (CONTINUATION SEE, MATCH LINE); a wall may be cut on the next sheet.
- `open_item_note`: X's alone beside a legend's "=" are its sample; "TO BE DETERMINED AT SITE PLAN SUBMISSION" says when.
- `dangling_reference`: the building code's [F/P - 0.25] is no sheet. `undefined_tag`: the drawing list names sheets, not tags.
- `concrete_item_no_detail`: silent on light pole bases when the set has a SITE LIGHTING DETAILS sheet (here a picture).
- Project scope: a sheet titled only FINISH LEGEND is interior finishes.

Rescanned with these: 4 findings (the 2 real ones, a water main station left as ??? and a glass type missing from its legend), none false. No text finding on the 43 older sets changed, and no older sheet prints ruler bars. All 44 local sets: 269 findings, 89% of the judged ones real; 39 of 48 findable bidder questions (two new ones, both missed).

| Set | Source | Box |
|---|---|---|
| Jennie Dean | `https://files-backend.assets.thrillshare.com/documents/asset/uploaded_file/4530/Mcps/`: `1d3ca0b7-ee77-4b54-9af4-01bc99b43601/JDES_BID_SET_-_Drawings_VOL1_2024_09_19.pdf`, then pages 1-131 of `f86c0d3b-31e4-4dde-9aa8-e8d3fc7e4009/JDES_BID_SET_-_Drawings_VOL2_2024_09_19.pdf`; addenda on `https://www.mcpsva.org` (ITB 22FY25) | .934,.94,.051,.047 |

## Unseen sets, sixteenth run (1 Jan 2027): a VA intensive care addition and a school cafeteria

Same rules: scanned with the untouched code first, no AI, OCR off.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| VA Salem, Consolidate Intensive Care Unit (general, architectural, structural, site) | 44 | 2 | 0 | 1 | 0 | 1 |
| Meridian Middle School cafeteria (the 15 sheets of Addendum 1 only) | 15 | 1 | 0 | 0 | 0 | 1 |
| **All thirty-six unseen sets** | 3,256 | 299 | 38 | 54 | 6 | 201 |

**1 of 3 real, and that one is a patient bed.** Over the thirty-six unseen sets: 31%, or 30% counting Sioux Falls' nine grid findings once. Neither set has public bidder questions (Salem's answers were an amendment that is no longer posted), so what was missed could only be judged by eye.

**Missed, seen by eye, both real and concrete:**

- Salem's new stair tower. S100's foundation plan puts the block wall's outside face 5'-9 1/2" from grid Q and 11'-11 3/8" from grid 14; AE901's basement stair plan puts the same face 6'-8 5/8" from Q and about 12'-10" from 14. About 11" apart both ways, so the footing is not under the architect's wall. The plans print different scales (1/8" and 1/4"), and no check compared a wall's printed distance from a grid line (**now found**, `wall_place_conflict` below).
- Meridian's exterior column piers. S1.01 prints TOCP = 1'-4" (above the floor) at the two exterior HSS8x8 columns, and the revised detail 4/S5.05 stops the pier under the paving: the addendum took the exposed bases off the detail and A2.10, not off the foundation plan.

Changed afterwards:

- Sheet numbers: a two-letter number in a box that says DRAWING TITLE is read ("Drawing Title AE901 STAIR PLANS"). Without an AI key 33 of Salem's 44 sheets had none, and were cited as "page 16". All stored title blocks of the other sets read as before.
- `existing_foundation_joint`: a separation joint on any structural sheet, also as Meridian spells it ("4" SEPERATION JOINT"), keeps the two buildings apart.
- `open_item_note`: X's in quote marks are being defined ('JOISTS MARKED "XXKSP" (DEPTH = "XX" AS SHOWN ON PLAN)').
- `unscheduled_mark`: a detail's own title under its scale line ("3/4" = 1'-0"" over "C8 SECTION") is no column mark.

Rescanned with these: Salem 1 finding (the bed), Meridian none. No text finding on the 41 older sets changed. All 43 local sets: 263 findings, 89% of the judged ones real; still 39 of 46 findable bidder questions.

| Set | Source | Box |
|---|---|---|
| Salem | `https://imlive.s3.amazonaws.com/Federal%20Government/ID82507407546829086423581074100501568723/`: `GENERAL.pdf`, `ARCHITECTURAL.pdf`, `STRUCTURAL.pdf`, `CIVIL.pdf` in that order | .712,.882,.05,.045 |
| Meridian | `https://files-backend.assets.thrillshare.com/documents/asset/uploaded_file/2699/Wasd/ed33d1bc-0bf5-40ad-825e-f365a0aec9e4/133301_Addendum_1.pdf`, pages 5-19 | .925,.938,.055,.03 |

## Unseen sets, fifteenth run (1 Jan 2027): a new VA clinic building and a hospital addition

Same rules: scanned with the untouched code first, no AI, OCR off.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| VA Sioux Falls outpatient mental health building (100% bid documents) | 102 | 20 | 1 | 12 | 0 | 7 |
| VA Providence, Building 1 addition (conformed general, structural and architectural sheets) | 70 | 1 | 0 | 0 | 0 | 1 |
| **All thirty-four unseen sets** | 3,197 | 296 | 38 | 53 | 6 | 199 |

**13 of 21 real, but nine of them were one problem** (grid line 2 drawn 4" off on every mechanical, plumbing and electrical plan). Over the thirty-four unseen sets: 31%, or 30% counting those nine once. Providence is a conformed set, its questions already answered on the sheets.

The one real concrete finding: the condensate pump detail on MH502 shows a 5" concrete pad, and SF102 pours 6" pads in the penthouse where the pump stands. **Missed, and found since:** SB101's entry canopy mat, "2'-6\" THICK … SIZE & REINF TO BE CONFIRMED", because the words broke over two lines.

Sioux Falls' 75 bidder questions are public and none is about concrete, so none went into the question list. Two others could be read off the drawings: question 74 (the mechanical plans cut sections on MH401, which is not in the set) is **now found**; question 50 (on AE201 the line marked EL 121'-7 1/2" is drawn above the one marked EL 125'-5 1/2") is not. A check for heights out of order was tried for it and dropped: over the older sets, columns of heights in tables and legends gave well over a hundred false ones.

Changed afterwards:

- `open_item_note`: "TO" and "BE CONFIRMED" may stand on two lines. On the older sets this also finds 9361's garage railing, "VERTICAL STEEL PIPE … OR HORIZONTAL CABLE RAILING, TO BE DETERMINED". Left out with it: a pier or pile designer's item (8027), "IF WIRED DIFFERENTLY … NEED TO BE CONFIRMED" (9610) and a supplier's sheet naming the "SITE DESIGN ENGINEER".
- `dangling_reference`: a sheet one discipline's own list names, and the set's index leaves out between its neighbours, is raised when every other sheet of its letters was uploaded.
- `grid_spacing`: one line out by one amount is one finding, whichever plans show it.
- `missing_detail`: a number running straight on into words ("10 MECHANICAL" in the drawing list, "2 HOUR FIRE-RESISTANCE …") is no detail number (`MAP_VERSION` 6).
- `schedule_missing`: "INDICATES CMU LINTEL LOCATION, SEE LINTEL SCHEDULE" in a plan's symbol list, with no lintel drawn, asks for nothing.
- `schedule_not_used`: a piece of a long model number (SI-H-5-DW-SE150-D) is no mark.

Rescanned with these: Sioux Falls 6 findings (2 real, 4 other trade), Providence none, none false on either. On the 37 older sets the text checks change one finding (the railing above) and the fleet shop's four grid findings become three. All 41 local sets: 262 findings, 89% of the judged ones real; still 39 of 46 findable bidder questions.

| Set | Source | Box |
|---|---|---|
| Sioux Falls | `https://imlive.s3.amazonaws.com/Federal%20Government/ID81835245380207038947375326045152109407/36E77619R0036-005.pdf`, then `…-006.pdf`; questions `…-0003001.pdf` | .93,.928,.045,.02 |
| Providence | `https://imlive.s3.amazonaws.com/Federal%20Government/ID174102358122819770709406887618257332068/36E77619R0086-003.pdf`, `…-008.pdf`, `…-009.pdf` | .93,.932,.045,.025 |

## Unseen sets, fourteenth run (31 Dec 2026): a VA office building and a school conversion

Same rules: scanned with the untouched code first, no AI, OCR off. The first set tried, Durham Elementary School C, turned out to be one already tested (eleventh run) and is not counted.

| Set | Sheets | Findings | Real | Real, other trade | Unclear | False |
|---|---|---|---|---|---|---|
| VA Gainesville administration building (structural sheets, Addendum 1) | 27 | 2 | 1 | 0 | 0 | 1 |
| VIEW Transition Academy, Loudoun County (the sheets of Addenda 3 and 5) | 59 | 9 | 2 | 1 | 0 | 6 |
| **All thirty-two unseen sets** | 3,025 | 275 | 37 | 41 | 6 | 191 |

**4 of 11 real: still 29% over the thirty-two unseen sets** (unclear left out). VIEW's published bidder questions hold none about concrete, and its sheets already carry the addenda; Gainesville's questions are not public.

The real ones: Gainesville's canopy foundation plan SJ-105 tags the stair pile cap PC-18 while SB-101 tags the same cap PC-21, and only PC-21 is in the pile cap schedule; VIEW's section 5/S515 is cut on 7/S204, a sheet that does not exist; its S502 sends the joist reinforcing to "X/SXX".

**Hidden from that run by a title block:** Gainesville prints a dash before every sheet number ("-SF-101"), so no number was read and the missing-sheet check skipped the set. With the dash read, it finds three more, all real: S-400 (to S-403), S-500 and S-503, old numbers left in the elevator pit, sump pit and pile cap details. (With an AI key the model may read such a number; not tried.)

Changed afterwards:

- Sheet numbers: a dash before or after the number in the box is ignored.
- `pier_off_grid`: the target symbol beside an elevation (a ring with two quarters filled) is no pier.
- `schedule_blank_cell`: a row whose own remark fills in for the blank (PC-3: "(9) #10 H - 3 EA WAY") is not blank.
- `dangling_reference`: "REFERENCE or REFER TO" in an abbreviation list points at nothing; "SHEETS A101 AND A102" points at both.
- `unscheduled_mark`: a sheet named second in such a list is no mark (A112 read as an appliance).
- `open_item_note`: a light fixture's "TBD FINISH" is chosen from samples like a colour. "FLOOR FINISH TBD" is still asked.

Rescanned with these: 7 findings, 6 real, 1 real other trade, none false. No finding on the 37 older sets changed. All 39 local sets: 255 findings, 89% of the judged ones real; still 39 of 46 findable bidder questions.

Seen by eye: Durham S1.2 stands an HSS8x8x1/2 column on footing CF9, and the base plate schedule on S5.1 lists only HSS4x4, HSS5x5, HSS7x7 and W8 (**now found**, below). Not built: Gainesville's typical pile cap detail 3/SJ-506 says "FIN FL EL. = 100'-0"" where the notes make the first floor 88'-2 3/4".

| Set | Source | Box |
|---|---|---|
| VA Gainesville | `https://imlive.s3.amazonaws.com/Federal%20Government/ID331832159935804054826006418601293656325/Attachment%2021%20-%20Supplemental%20Drawings%20-%20STR.pdf` | .878,.93,.05,.022 |
| VIEW Academy | `https://files-backend.assets.thrillshare.com/documents/asset/uploaded_file/4461/Support/3ea83320-9f83-4b79-885a-e6bf438b7ff3/LCPS_VIEW-TA_ADDENDUM-3_20261029.pdf`, pages 55-81 without 60, 64 and 79, then `.../3624d157-3df4-4906-85cf-94e4a46c6747/LCPS_VIEW-TA_ADDENDUM-5_20261111.pdf`, pages 103-137 | .905,.93,.07,.045 |

## One wall, two places (1 Jan 2027)

New check `wall_place_conflict` (`workers/src/wall_places.py`, off the PDF): a structural and an architectural plan dimension one wall from the same grid line at two distances. Found on VA Salem: S100 puts the new stair's 8" block wall 5'-9 1/2" from grid Q, AE901 puts it 6'-8 5/8" from Q, so the foundation is 11" off the wall.

- A wall counts only where its own sheet prints the distance and draws it true, so the sheets need no common scale and no lining up. Same wall: same thickness (an architect's brick and cavity are other layers), same side of the grid line, same stretch along it. 3" to 24" apart.
- Silent when another plan of either discipline draws the wall where the other one has it, and on framing plans (a beam beside its deck edge is drawn like a wall: 9610 S101, Navy S-132).
- Measured on all 43 local sets: that wall is the only finding. One positive case, so its precision on other sets is unmeasured.
- Tried and left out: comparing with walls the architect draws but does not dimension from that grid line. It gave 52 findings on 12 sets; the two looked at closely were a roof panel (Grand Island A205) and a bay to a grid line whose bubble is pushed aside (8027 S101), and most of the rest pair walls at unlikely places. That is why the same stair's distance from grid 14 (11'-11 3/8" against 12'-10") is not raised too: AE901 gives it only as a string of four dimensions.
- Salem rescanned: 2 findings (this one and the patient bed). All 43 local sets: 264 findings, 89% of the judged ones real; still 39 of 46 findable bidder questions.
- Blind where the walls are pictures or dashed, where the text of a dimension was moved off its middle, and where the two sheets name the grid line differently.

## Columns the base plate schedule leaves out (1 Jan 2027)

New check `base_plate_missing` (`workers/src/base_plates.py`, text, a sheet check, so every By element review runs it): a steel column size on a foundation plan that the base plate schedule does not list, so its plate, anchor rods and embedment are not given. Found on Durham: S1.2 stands an HSS8x8x1/2 column on footing CF9, and S5.1's schedule lists HSS4x4, HSS5x5, HSS7x7 and W8. Detail A/S1.5, called out at that column, shows only what hangs on it.

- Of the 44 local projects, six have a base plate schedule keyed by column size on sheets this reads (Cooper, Durham, VA Gainesville, both Navy sets, 8027); that column is the only finding. One positive case, so its precision on other sets is unmeasured.
- Two traps the other sets showed, each now a rule: VA Gainesville's COLUMN SCHEDULE lists HSS4x4 posts that start above the second floor and have no base on the foundation, so only foundation plans are read; 8027's HSS14x6 columns are tagged BP3, a plate detailed beside the schedule.
- Sizes are compared by outside size or nominal depth only. A column with another wall thickness or weight than the schedule's is not raised, nor is a schedule written by plate mark with no column sizes (9358, 9610).

## New footings against an existing foundation (31 Dec 2026)

New check `existing_foundation_joint` (`workers/src/existing_joints.py`, a sheet check, so every By element review runs it): a structural note sets the new footing against the existing one (matches its bottom, top or step, or abuts it) and no structural sheet dowels, drills, isolates or details new foundation to existing. Found on Rockford S101 and S102; the engineer's Addendum 3 added "DRILLED AND EPOXY REBAR FROM FOOTING AND FOUNDATION WALL INTO THE EXISTING", and those two corrected sheets, read by OCR, are taken as answered.

- Of the 35 sets, three others match a new foundation to an existing one (8981, 9289, State Center); each details the joint and stays silent. No other finding on any set changed. One positive case, so its precision on other sets is unmeasured.
- A slab dowelled to the old slab or wall (Rockford S401 details 1 and 7) is no answer. An EXISTING FOOTING label alone is not a meeting (7952's belongs to the neighbour), nor is "WHERE NEW FOOTINGS ABUT EXISTING" in the general notes (9361).
- Any order of words counts as an answer: a turned sheet's OCR lines come last line first.

Found on the way: S401 and S402 had never been read by OCR. Their notes are drawn as strokes, but the slab mesh is 393 typed X's, which counted as words. `page_ocr.plan` now leaves out one letter that is at least half of a sheet's words; over ~4,100 cached pages it changes those two only. `OCR_VERSION` is unchanged, so a sheet already examined is read this way only when its PDF is uploaded again.
