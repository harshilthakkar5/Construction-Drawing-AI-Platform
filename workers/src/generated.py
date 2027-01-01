"""Contracts shared with the Node API — GENERATED, do not edit.

Written by packages/shared/codegen.mjs from packages/shared/src/index.ts,
which is the single source for queue names, job payload fields and object
keys. Editing this file by hand is pointless: `npm test` regenerates it and
fails if the checked-in copy differs.

    npm run codegen -w @cdip/shared
"""

from __future__ import annotations

# --- Queue names ---

PROCESS_DOCUMENT_QUEUE = "process-document"
SCRAPE_REGION_QUEUE = "scrape-region"
SUMMARIZE_PORTION_QUEUE = "summarize-portion"
SUMMARIZE_PROJECT_QUEUE = "summarize-project"
RFI_SCAN_QUEUE = "rfi-scan"
RFI_REVIEW_QUEUE = "rfi-review"
RFI_PACKAGE_QUEUE = "rfi-package"
RFI_FULL_SCAN_QUEUE = "rfi-full-scan"

# --- Object keys (Spaces/MinIO bucket layout) ---

def original_pdf_key(project_id: str, document_id: str) -> str:
    return f"projects/{project_id}/pdfs/{document_id}/original.pdf"

def page_image_key(project_id: str, document_id: str, page: int) -> str:
    return f"projects/{project_id}/pdfs/{document_id}/pages/{page}.png"

def page_thumb_key(project_id: str, document_id: str, page: int) -> str:
    return f"projects/{project_id}/pdfs/{document_id}/thumbs/{page}.jpg"

def page_text_key(project_id: str, document_id: str, page: int) -> str:
    return f"projects/{project_id}/pdfs/{document_id}/text/{page}.txt"

def review_evidence_key(project_id: str, run_id: str, evidence_id: str) -> str:
    return f"projects/{project_id}/rfi-reviews/{run_id}/evidence/{evidence_id}.png"

def rfi_package_key(project_id: str, package_id: str) -> str:
    return f"projects/{project_id}/rfi-packages/{package_id}.pdf"

def rfi_diagnostics_key(project_id: str, kind: str, run_id: str) -> str:
    return f"projects/{project_id}/rfi-diagnostics/{kind}-{run_id}.zip"


# --- Job payload fields ---

# name -> (payload key, python attribute, is_optional, cast)
JOB_FIELDS: dict[str, tuple[tuple[str, str, bool, str], ...]] = {
    "processDocument": (
        ("projectId", "project_id", False, "str"),
        ("documentId", "document_id", False, "str"),
        ("spacesKey", "spaces_key", False, "str"),
    ),
    "scrapeRegion": (
        ("projectId", "project_id", False, "str"),
        ("regionVersion", "region_version", False, "int"),
        ("documentId", "document_id", True, "str"),
    ),
    "summarizePortion": (
        ("projectId", "project_id", False, "str"),
        ("portionId", "portion_id", False, "str"),
        ("requestedById", "requested_by_id", True, "str"),
        ("detail", "detail", True, "str"),
    ),
    "summarizeProject": (
        ("projectId", "project_id", False, "str"),
        ("detail", "detail", True, "str"),
    ),
    "rfiScan": (
        ("projectId", "project_id", False, "str"),
        ("scanId", "scan_id", False, "str"),
    ),
    "rfiReview": (
        ("runId", "run_id", False, "str"),
    ),
    "rfiPackage": (
        ("packageId", "package_id", False, "str"),
    ),
    "rfiFullScan": (
        ("scanId", "scan_id", False, "str"),
        ("mode", "mode", False, "str"),
    ),
}


# --- Why a job stopped: raw error text -> plain-words kind (doc_errors.py) ---

PROBLEM_RULES = [
    [
        "disk",
        "no space left on device|disk quota",
    ],
    [
        "memory",
        "memoryerror|out of memory|cannot allocate|could not create a primitive",
    ],
    [
        "offline",
        "getaddrinfo|name ?resolution|failed to resolve|nodename nor servname|network is unreachable|no route to host|internet connection|failed to fetch|networkerror|load failed",
    ],
    [
        "storage",
        "nosuchkey|nosuchbucket|accessdenied|getobject|headobject|endpoint url|botocore",
    ],
    [
        "disabled",
        "summaries disabled|_enabled=false|\\bis (?:switched |turned )?off\\b|=off\\b",
    ],
    [
        "ai_credits",
        "credit balance|insufficient[_ ](?:quota|balance|funds)|billing|payment required|\\b402\\b|exceeded your (?:current )?quota|plan limit|trial key|out of credits?",
    ],
    [
        "ai_key",
        "invalid[ _-]?(?:x-)?api[ _-]?key|api key not valid|incorrect api key|authentication[_ ]error|unauthori[sz]ed|\\b401\\b|permission[_ ]denied|no (?:anthropic|gemini|voyage|cohere)_api_key|no api key|api_key (?:is )?not set",
    ],
    [
        "ai_busy",
        "rate[ _-]?limit|too many requests|\\b429\\b|overloaded|\\b529\\b|resource[_ ]exhausted|service unavailable|\\b50[234]\\b|internal server error",
    ],
    [
        "worker_stopped",
        "worker stopped|stopped responding|presumed dead",
    ],
    [
        "nothing_to_read",
        "no pages with extracted text|no page summaries|no portion summaries",
    ],
    [
        "ai_reply",
        "nothing citable|invalid json|not valid json|could not be parsed",
    ],
    [
        "pdf_damaged",
        "filedataerror|cannot open broken|broken document|format error|password|encrypted|not a pdf|no objects found|zlib",
    ],
    [
        "connection",
        "connection (?:refused|reset|aborted|error)|timed? ?out|operationalerror|qdrant|could not connect",
    ],
    [
        "invalid_input",
        "validation failed",
    ],
    [
        "not_found",
        "^not found$",
    ],
]

PROBLEMS = {
    "ai_credits": {
        "title": "The AI service has run out of credit",
        "action": "Ask your administrator to top up the AI account, then try again.",
    },
    "ai_key": {
        "title": "The AI service connection isn't set up correctly",
        "action": "Ask your administrator to check the AI service key, then try again.",
    },
    "ai_busy": {
        "title": "The AI service is busy right now",
        "action": "Wait a few minutes and try again.",
    },
    "offline": {
        "title": "This computer lost its internet connection",
        "action": "Check the internet connection. It tries again by itself, and pages already read are kept.",
    },
    "storage": {
        "title": "We couldn't fetch the uploaded file",
        "action": "Try again. If it keeps failing, delete the document and upload it again.",
    },
    "pdf_damaged": {
        "title": "This PDF looks damaged or password-protected",
        "action": "Save or export it again from your PDF software without a password, then upload it again.",
    },
    "not_pdf": {
        "title": "This file isn't a PDF",
        "action": "Delete it and upload the drawing set as a PDF.",
    },
    "malware": {
        "title": "The virus scan flagged this file",
        "action": "Delete it and upload a clean copy.",
    },
    "scan_unavailable": {
        "title": "The virus scanner wasn't available",
        "action": "Delete it and upload it again in a few minutes.",
    },
    "memory": {
        "title": "The server ran out of memory on this file",
        "action": "Ask your administrator to give the processing server more memory, then try again.",
    },
    "disk": {
        "title": "The server ran out of disk space",
        "action": "Ask your administrator to free up space, then try again.",
    },
    "connection": {
        "title": "A connection between our services dropped",
        "action": "Try again. Pages already read are kept.",
    },
    "ai_reply": {
        "title": "The AI's answer couldn't be used",
        "action": "Try again. It usually works the second time.",
    },
    "nothing_to_read": {
        "title": "There's no readable text to work from yet",
        "action": "Check that the drawings finished processing and their sheets are categorised, then try again.",
    },
    "disabled": {
        "title": "This feature is switched off on the server",
        "action": "Ask your administrator to turn it on.",
    },
    "worker_stopped": {
        "title": "The processing server stopped while working on this",
        "action": "Try again. Work already finished is kept.",
    },
    "invalid_input": {
        "title": "Some of the details entered aren't valid",
        "action": "Check what you entered and try again.",
    },
    "not_found": {
        "title": "That item no longer exists",
        "action": "Refresh the page. It may have been deleted.",
    },
    "unknown": {
        "title": "Something went wrong",
        "action": "Try again. If it keeps failing, contact support.",
    },
}

TECHNICAL_PATTERN = "[A-Za-z]+(?:Error|Exception)\\b|\\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\\b|https?:\\/\\/|\\b[0-9a-f]{8}-[0-9a-f]{4}-|\\b(?:HTTP|status|code)[ =:]*\\d{3}\\b|\\bat \\S+ \\(|\\.(?:py|ts|js)\\b|[{}]|→|errno|traceback|prisma|psycopg|botocore|\\bsql\\b|\\bnull\\b|\\bundefined\\b|internal error|env file|worker log"

RFI_CHECK_LABELS = {
    "dangling_reference": "Sheet referenced but not in the set",
    "unscheduled_mark": "Mark with no row in its schedule",
    "schedule_not_used": "Schedule whose marks no drawing calls out",
    "open_item_note": "Note left open on the drawing (TBD / verify)",
    "grid_mismatch": "Grid line named differently between drawings",
    "tag_value_conflict": "Same equipment tag, different rating on two drawings",
    "illegible_schedule": "Schedule pasted as a picture too coarse to read",
    "missing_plan_level": "Level missing from a series of plans",
    "unmarked_element": "Element drawn with no type mark",
    "unsized_column": "Column in the schedule with no size",
    "twin_column_cap": "Pier cap carrying two columns with no detail called out",
    "untagged_pile_cap": "Pile cap drawn with no tag or size",
    "missing_detail": "Detail reference that leads to no detail, or to the wrong one",
    "tag_missing_length": "Tag printed without its length",
    "undefined_tag": "Tag used but never named on the drawings",
    "door_not_on_plan": "Door in the schedule but not tagged on any plan",
    "deferral_loop": "Two drawings each refer to the other for one value",
    "pit_depth_conflict": "Pit given two different depths",
    "stair_gap": "Concrete steps with no detail, or risers that do not add up",
    "concrete_item_no_detail": "Concrete item with no detail or size",
    "datum_conflict": "Project elevation not tied to one site elevation",
    "slab_thickness_conflict": "Slab on grade thickness differs from structural",
    "element_value_conflict": "Element given two different values",
    "level_elevation_conflict": "Level marked at two different elevations",
    "footing_top_at_slab": "Top of footing as high as the slab",
    "mark_note_conflict": "Plan note at a mark differs from its schedule entry",
    "footing_size_conflict": "Footing detail sized differently from its schedule mark",
    "wall_without_section": "Foundation wall with no section cut through it",
    "wall_material_conflict": "CMU and concrete wall sections on walls drawn alike",
    "slab_opening_conflict": "Slab opening missing or another size on the structural plan",
    "wall_thickness_conflict": "Wall drawn one thickness on the plan and dimensioned another in its section",
    "footing_without_piles": "Loaded column footing drawn with no pile, where the others have them",
    "footing_removal_narrow": "Slab removal narrower than the new footing on it",
    "slab_recess_not_structural": "Recessed slab the architect labels, not on the foundation plan",
    "schedule_blank_cell": "Schedule cell left blank where every other row fills it",
    "topping_conflict": "Concrete topping the architect and structural give differently",
    "trench_drain_missing": "Trench drain on the plumbing plan only",
    "existing_wall_new_footing": "Wall labeled existing with a new footing mark",
    "floor_finish_conflict": "Concrete floor finish differs between plan and schedule",
    "parapet_not_structural": "CMU parapet missing from the structural drawings",
    "section_extent_unclear": "Two sections cut one wall, with no extent shown",
    "wall_top_missing": "Site walls with no top elevation on the grading plan",
    "opening_wider_than_lintels": "Brick over glazing wider than any scheduled lintel",
    "roof_plan_missing": "Roof deck called out with no roof plan",
    "schedule_missing": "Schedule referred to that the set does not have",
    "base_plate_missing": "Column size missing from the base plate schedule",
    "existing_foundation_joint": "New footing meets an existing one with no connection shown",
    "design_delegated_drawn": "Design left to the contractor on a detail that gives it",
    "pit_base_missing": "Concrete pit with nothing shown under its slab",
    "expansion_joint_no_floor": "Expansion joint in the walls, not shown in the floor",
    "empty_tag": "Tag on a plan with nothing written in it",
    "wall_layout_conflict": "Wall on the structural plan missing from the architectural plan",
    "wall_place_conflict": "Wall dimensioned from one grid line at two distances",
    "pier_off_grid": "Pier drawn off its grid line with no dimension",
    "pier_above_grade_beam": "Pier top above the bottom of its grade beam",
    "pilaster_width": "Pilaster drawn a different width from its detail",
    "detail_location": "Detail titled at a grid the plan does not have",
    "deferred_at_grid": "Detail says SEE PLAN; plan gives no dimension there",
    "schedule_plan_loop": "Schedule and plan point at each other for a value",
    "column_mismatch": "Column drawn differently on two drawings",
    "grid_spacing": "Grid lines drawn a different distance apart on two drawings",
}

RFI_SCOPE_TOPICS = [
    {
        "id": "rebar",
        "label": "Rebar detailing",
        "hint": "bar sizes and spacing, laps and splices, stirrups and ties, dowels, hooks, clear cover",
        "categories": [
            "Reinforcement",
        ],
        "elements": [
            "CE-01-05",
            "CE-12-03",
        ],
        "pattern": "\\b(?:re-?bars?|reinforcing|reinforcement|stirrups?|hoops|tie spacing|ties and spacing|bar (?:sizes?|spacing|callouts?|lengths?)|(?:top|bottom|side|trim|dowel|starter|vertical|horizontal) bars?|lap (?:splices?|lengths?)|development lengths?|dowels?|dowell?ed|standard hooks?|clear cover)\\b",
        "sheets": "",
    },
    {
        "id": "interiors",
        "label": "Interior finishes, casework and millwork",
        "hint": "interior elevations, cabinets and countertops, finish, furniture and signage plans",
        "categories": [],
        "elements": [],
        "pattern": "\\b(?:casework|millwork|cabinets?|countertops?)\\b",
        "sheets": "\\b(?:INTERIOR ELEVATIONS?|FINISH (?:FLOOR )?PLANS?|FURNITURE (?:(?:&|AND) EQUIPMENT )?(?:PLANS?|LAYOUTS?|SCHEDULES?)|SIGN (?:MESSAGE SCHEDULES?|LOCATION (?:PLANS?|ELEVATIONS?))|(?:CASEWORK|MILLWORK|SIGNAGE)(?:\\s*-)?\\s+(?:PLANS?|ELEVATIONS?|DETAILS?|SCHEDULES?)|(?:DETAILS?|ELEVATIONS?|PLANS?)(?:\\s*-)?\\s+(?:CASEWORK|MILLWORK|SIGNAGE))\\b",
        "titles": "^FINISH LEGENDS?$",
    },
]

RFI_DEFAULT_OUT_OF_SCOPE = [
    "rebar",
    "interiors",
]


# --- Targeted RFI review: check catalogue and depth caps ---

RFI_REVIEW_CHECKS = [
    {
        "id": "G01",
        "sourceSection": "General",
        "sourceQuestionNumber": 1,
        "originalQuestion": "what are the Grid to Grid Dimensions, compare the grids with architecture if there is any mismatch isolate and highlight",
        "label": "Grid names and grid-to-grid dimensions",
        "requiredObservations": [
            "grid label",
            "grid pair",
            "dimension between the pair",
            "units",
            "level/view",
            "which end of the line",
        ],
        "query": "grid line grid dimension spacing",
        "applicability": {
            "always": True,
            "keywords": [],
        },
        "comparisonRules": "Compare architectural and structural grids for the SAME area and level. Resolve renamed or jogged grids, orientation and explicit offsets before calling a mismatch.",
        "candidateRules": "A candidate needs the same grid pair dimensioned differently, or one grid line named differently, on two localized sources.",
        "deterministic": "grid_mismatch",
        "geometryAids": [],
        "views": [],
    },
    {
        "id": "G02",
        "sourceSection": "General",
        "sourceQuestionNumber": 2,
        "originalQuestion": "Find all the Level and there elevation from the drawings set, compare the Levels with architecture if there is any mismatch isolate and highlight",
        "label": "Levels and their elevations",
        "requiredObservations": [
            "level name",
            "elevation",
            "units",
            "vertical datum",
            "source view",
        ],
        "query": "level elevation datum T.O.S. top of slab finish floor",
        "applicability": {
            "always": True,
            "keywords": [],
        },
        "comparisonRules": "Normalize level aliases (LEVEL 5 / L5 / 5TH FLOOR) and datums before comparing. Structural top of slab and architectural finish floor differ by design; compare like with like.",
        "candidateRules": "A candidate needs one level given two different elevations on the same datum by two localized sources.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "section",
        ],
    },
    {
        "id": "F01",
        "sourceSection": "Foundations",
        "sourceQuestionNumber": 1,
        "originalQuestion": "What are all the isolated footing types in the floor plans and foundation schedules, location sizes, and elevation.",
        "label": "Isolated footings",
        "requiredObservations": [
            "footing mark/type",
            "instance location from grids",
            "size",
            "elevation",
            "schedule row",
        ],
        "query": "isolated footing spread footing schedule F1 size elevation",
        "applicability": {
            "always": False,
            "keywords": [
                "FOOTING",
                "FOUNDATION",
                "FTG",
                "SPREAD",
            ],
        },
        "comparisonRules": "Match plan instances to schedule rows by mark. A size given by type in the schedule is not missing from the instance.",
        "candidateRules": "A candidate needs a mark with no schedule row, a schedule size contradicted elsewhere, or an instance with no locating information after plans, schedules and details were searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "schedule",
        ],
    },
    {
        "id": "F02",
        "sourceSection": "Foundations",
        "sourceQuestionNumber": 2,
        "originalQuestion": "What are all the Wall footing in the floor plans and foundation schedule, also find there size location and elevation from grids.",
        "label": "Wall footings",
        "requiredObservations": [
            "wall footing mark/type",
            "segment extent",
            "size",
            "location from grids",
            "elevation",
            "reference face or centerline",
        ],
        "query": "wall footing continuous footing strip footing schedule size elevation",
        "applicability": {
            "always": False,
            "keywords": [
                "WALL FOOTING",
                "CONTINUOUS FOOTING",
                "STRIP FOOTING",
                "WF",
                "FOUNDATION",
            ],
        },
        "comparisonRules": "Match segments and extents; compare only the same reference (face vs centerline).",
        "candidateRules": "A candidate needs a segment whose size, location or elevation conflicts between sources, or cannot be located after the relevant sections were searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "schedule",
        ],
    },
    {
        "id": "F03",
        "sourceSection": "Foundations",
        "sourceQuestionNumber": 3,
        "originalQuestion": "what are all the Mat foundation in floor plans and foundation schedules.",
        "label": "Mat foundations",
        "requiredObservations": [
            "mat mark",
            "presence on plan",
            "schedule row",
            "stated extents, thickness and elevation where given",
        ],
        "query": "mat foundation mat slab raft schedule thickness",
        "applicability": {
            "always": False,
            "keywords": [
                "MAT",
                "RAFT",
                "FOUNDATION",
            ],
        },
        "comparisonRules": "Reconcile presence and identity between plans and schedules. Extents and thickness are supporting attributes, not mandatory fields.",
        "candidateRules": "A candidate needs a mat on one source that the other contradicts or omits.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "schedule",
        ],
    },
    {
        "id": "F04",
        "sourceSection": "Foundations",
        "sourceQuestionNumber": 4,
        "originalQuestion": "Are there any piles in the floor plans, if so what are the size and location.",
        "label": "Piles",
        "requiredObservations": [
            "pile presence",
            "pile mark/type",
            "size",
            "location from grids",
            "pile cap it belongs to",
        ],
        "query": "pile pile cap pile schedule diameter capacity location",
        "applicability": {
            "always": False,
            "keywords": [
                "PILE",
                "PC",
                "CAISSON",
                "PIER",
                "FOUNDATION",
            ],
        },
        "comparisonRules": "Distinguish individual piles from pile caps. Match pile types to their legend or schedule.",
        "candidateRules": "A candidate needs a pile or pile cap whose size or location conflicts between sources, or cannot be located.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "schedule",
        ],
    },
    {
        "id": "FL01",
        "sourceSection": "Floor",
        "sourceQuestionNumber": 1,
        "originalQuestion": "What are the floor edges location from Grids",
        "label": "Floor edge locations",
        "requiredObservations": [
            "edge segment",
            "reference grid",
            "offset",
            "face/edge convention",
        ],
        "query": "slab edge floor edge dimension from grid edge of slab",
        "applicability": {
            "always": False,
            "keywords": [
                "SLAB",
                "FLOOR",
                "EDGE",
                "PLAN",
                "LEVEL",
            ],
        },
        "comparisonRules": "Compare the same edge on corresponding architectural and structural plans; account for intentional setbacks.",
        "candidateRules": "A candidate needs one edge located differently by two sources, or an edge with no locating dimension after enlarged plans and details were searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [],
    },
    {
        "id": "FL02",
        "sourceSection": "Floor",
        "sourceQuestionNumber": 2,
        "originalQuestion": "What are the Floor top Elevation and Thickness",
        "label": "Floor top elevation and thickness",
        "requiredObservations": [
            "slab zone",
            "top elevation",
            "thickness",
            "units",
            "datum",
        ],
        "query": "slab thickness top of slab elevation T.O.S. floor elevation",
        "applicability": {
            "always": False,
            "keywords": [
                "SLAB",
                "FLOOR",
                "T.O.S",
                "TOS",
                "LEVEL",
                "PLAN",
            ],
        },
        "comparisonRules": "Distinguish structural top of slab from finish floor, and local thickening from the typical thickness.",
        "candidateRules": "A candidate needs one zone given two different elevations or thicknesses by two sources on the same datum.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "section",
        ],
    },
    {
        "id": "FL03",
        "sourceSection": "Floor",
        "sourceQuestionNumber": 3,
        "originalQuestion": "are there any stepping in floor, if yes what are the location and elevation different at stepping",
        "label": "Floor steps",
        "requiredObservations": [
            "step location/extent",
            "elevation each side",
            "difference (derived, with its operands)",
        ],
        "query": "slab step depression drop elevation change recess",
        "applicability": {
            "always": False,
            "keywords": [
                "STEP",
                "DEPRESS",
                "RECESS",
                "DROP",
                "SLAB",
                "FLOOR",
            ],
        },
        "comparisonRules": "A documented step is an inventory item, not an RFI. Compare the step on plan with its section.",
        "candidateRules": "A candidate needs a step whose elevations disagree between plan and section, or a step with no elevations anywhere searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "section",
        ],
    },
    {
        "id": "FL04",
        "sourceSection": "Floor",
        "sourceQuestionNumber": 4,
        "originalQuestion": "are there any slop on the floor, if yes what is the sloping direction span and sloping percentage",
        "label": "Floor slopes",
        "requiredObservations": [
            "sloped zone",
            "direction",
            "horizontal run",
            "rise or slope as printed",
            "percentage (derived only when rise and run are both supported)",
        ],
        "query": "slope slope to drain per foot ramp spot elevation",
        "applicability": {
            "always": False,
            "keywords": [
                "SLOPE",
                "RAMP",
                "DRAIN",
                "PER FT",
                "%",
            ],
        },
        "comparisonRules": "Convert ratio to percent only with a known convention: 100 x rise / horizontal run, marked derived.",
        "candidateRules": "A candidate needs a slope whose direction, run or rate conflicts between sources, or a sloped zone with no rate anywhere searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "section",
        ],
    },
    {
        "id": "C01",
        "sourceSection": "Columns & Shear walls",
        "sourceQuestionNumber": 1,
        "originalQuestion": "Find all the columns in the floor plans and columns schedule, find sizes, location from Grids and base and top elevation of all the columns.",
        "label": "Columns: size, location, base and top",
        "requiredObservations": [
            "column mark",
            "instance location from grids",
            "size",
            "base elevation",
            "top elevation",
            "schedule row",
        ],
        "query": "column schedule column size mark location grid base top elevation",
        "applicability": {
            "always": False,
            "keywords": [
                "COLUMN",
                "COL",
                "C-",
                "PLAN",
                "FRAMING",
            ],
        },
        "comparisonRules": "Match instances by mark AND level. Size changes up the building and transfers are not conflicts.",
        "candidateRules": "A candidate needs a column shown at a different place or size on two sources for the same level, or with no base/top elevation after the schedule and sections were searched.",
        "deterministic": "column_mismatch",
        "geometryAids": [],
        "views": [
            "schedule",
        ],
    },
    {
        "id": "C02",
        "sourceSection": "Columns & Shear walls",
        "sourceQuestionNumber": 2,
        "originalQuestion": "Find all the shear Wall or Core wall in the floor plan, find sizes, location from Grids and base and top elevation of all the Core Walls.",
        "label": "Shear and core walls",
        "requiredObservations": [
            "wall mark",
            "thickness",
            "location from grids (face or centerline)",
            "base elevation",
            "top elevation",
        ],
        "query": "core wall shear wall location grid thickness wall schedule",
        "applicability": {
            "always": False,
            "keywords": [
                "CORE",
                "SHEAR WALL",
                "SHEARWALL",
                "SW-",
                "WALL",
            ],
        },
        "comparisonRules": "Localize wall faces or centerlines consistently and compare corresponding views of the same level.",
        "candidateRules": "A candidate needs a wall at a different place or thickness on two sources, or with no locating dimension after sections were searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "schedule",
        ],
    },
    {
        "id": "C03",
        "sourceSection": "Columns & Shear walls",
        "sourceQuestionNumber": 3,
        "originalQuestion": "if any column is centered to grid, most probably it is not dimensioned from grid, but if any column is off from the grids and not dimensioned from grid isolate and highlight.",
        "label": "Off-grid columns without a locating dimension",
        "requiredObservations": [
            "column mark",
            "centred on the grid crossing or not",
            "governing locating dimension if off grid",
            "where that dimension is",
        ],
        "query": "column offset from grid dimension column location enlarged plan",
        "applicability": {
            "always": False,
            "keywords": [
                "COLUMN",
                "COL",
                "C-",
                "PLAN",
                "FRAMING",
            ],
        },
        "comparisonRules": "A centred column needs no offset dimension. An off-grid column is located only by a printed dimension, note, enlarged detail or schedule — never by a measurement of the drawing.",
        "candidateRules": "A candidate needs an off-grid column with no locating dimension after dimension chains, notes, enlarged details and schedules were searched. Unreadable is insufficient evidence, not a candidate.",
        "deterministic": None,
        "geometryAids": [
            "column_grid_offsets",
        ],
        "views": [],
    },
    {
        "id": "B01",
        "sourceSection": "Beams",
        "sourceQuestionNumber": 1,
        "originalQuestion": "what is the start and end of the beams with reference to grids",
        "label": "Beam start and end",
        "requiredObservations": [
            "beam mark",
            "start location from grids",
            "end location from grids",
            "endpoint convention (support, face or centerline)",
        ],
        "query": "beam framing plan beam span support grid",
        "applicability": {
            "always": False,
            "keywords": [
                "BEAM",
                "FRAMING",
                "GIRDER",
                "JOIST",
                "B-",
            ],
        },
        "comparisonRules": "Compare only equivalent endpoint references (support vs face vs centerline).",
        "candidateRules": "A candidate needs a beam whose ends are located differently by two sources, or cannot be located after framing details were searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [],
    },
    {
        "id": "B02",
        "sourceSection": "Beams",
        "sourceQuestionNumber": 2,
        "originalQuestion": "what is the size of the beam.",
        "label": "Beam size",
        "requiredObservations": [
            "beam mark/type",
            "size or section",
            "units",
        ],
        "query": "beam schedule beam size section W shape depth",
        "applicability": {
            "always": False,
            "keywords": [
                "BEAM",
                "FRAMING",
                "GIRDER",
                "JOIST",
                "B-",
            ],
        },
        "comparisonRules": "Reconcile framing tags, schedules and sections, including legitimate variation along one member.",
        "candidateRules": "A candidate needs one beam given two sizes by two sources, or a tagged beam with no size anywhere searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "schedule",
        ],
    },
    {
        "id": "B03",
        "sourceSection": "Beams",
        "sourceQuestionNumber": 3,
        "originalQuestion": "what is the elevation of the beams.",
        "label": "Beam elevation",
        "requiredObservations": [
            "beam mark",
            "elevation",
            "datum",
            "reference surface (top, bottom or centerline)",
        ],
        "query": "beam elevation top of beam T.O.B. bottom of beam soffit",
        "applicability": {
            "always": False,
            "keywords": [
                "BEAM",
                "FRAMING",
                "GIRDER",
                "T.O.B",
                "TOB",
            ],
        },
        "comparisonRules": "Distinguish top, bottom and centerline; account for documented slopes and steps.",
        "candidateRules": "A candidate needs one beam at two elevations on the same reference by two sources, or no elevation anywhere searched.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "section",
        ],
    },
    {
        "id": "O01",
        "sourceSection": "Openings",
        "sourceQuestionNumber": 1,
        "originalQuestion": "Find all the openings in the floors and walls (slab openings, shafts, shear wall openings), find their sizes, location from Grids and sill height, if any opening is not dimensioned isolate and highlight.",
        "label": "Floor and wall openings",
        "requiredObservations": [
            "opening (floor/slab or wall, and its mark if any)",
            "size",
            "location from grids or a wall end",
            "sill height for a wall opening",
            "the view that shows it",
        ],
        "query": "opening slab opening floor opening shaft penetration wall opening sill height dimension",
        "applicability": {
            "always": False,
            "keywords": [
                "OPENING",
                "OPENINGS",
                "SHAFT",
                "PENETRATION",
                "SLEEVE",
                "SILL",
            ],
        },
        "comparisonRules": "Compare the same opening on corresponding architectural and structural plans or elevations of one level. An opening only one discipline draws (a duct or pipe sleeve) is not a conflict by itself.",
        "candidateRules": "A candidate needs one opening sized or located differently by two sources, or an opening drawn with no size, no locating dimension, or (in a wall) no sill height after plans, elevations and details were searched. Unreadable is insufficient evidence, not a candidate.",
        "deterministic": None,
        "geometryAids": [],
        "views": [
            "elevation",
        ],
    },
]

RFI_REVIEW_DEPTHS = {
    "quick": {
        "label": "Quick",
        "chunks": 24,
        "visualPages": 4,
        "cropsPerPage": 2,
        "pairWindows": 2,
        "hitsPerQuery": 12,
        "referencePages": 2,
        "maxBatches": 1,
        "maxTotalTokens": 200000,
    },
    "standard": {
        "label": "Standard",
        "chunks": 48,
        "visualPages": 8,
        "cropsPerPage": 3,
        "pairWindows": 4,
        "hitsPerQuery": 24,
        "referencePages": 4,
        "maxBatches": 2,
        "maxTotalTokens": 500000,
    },
    "deep": {
        "label": "Deep",
        "chunks": 96,
        "visualPages": 14,
        "cropsPerPage": 4,
        "pairWindows": 6,
        "hitsPerQuery": 36,
        "referencePages": 8,
        "maxBatches": 4,
        "maxTotalTokens": 1200000,
    },
}

RFI_REVIEW_CATALOGUE_VERSION = "2026-10-14.2"
RFI_REVIEW_INPUT_LIMITS = {
    "min": 20000,
    "max": 400000,
    "default": 120000,
}
RFI_REVIEW_THINKING_LIMITS = {
    "min": 1024,
    "max": 32000,
}


# --- Scoped scans: questions answered by code, custom question ids ---

RFI_QUESTION_CODE_CHECKS = {
    "G01": [
        "grid_mismatch",
        "grid_spacing",
    ],
    "F01": [
        "schedule_plan_loop",
        "footing_without_piles",
    ],
    "F02": [
        "schedule_plan_loop",
        "footing_size_conflict",
        "footing_top_at_slab",
        "wall_without_section",
        "wall_material_conflict",
        "footing_removal_narrow",
        "section_extent_unclear",
    ],
    "F04": [
        "unmarked_element",
        "twin_column_cap",
        "untagged_pile_cap",
        "schedule_plan_loop",
        "tag_missing_length",
        "pier_off_grid",
        "pier_above_grade_beam",
        "footing_without_piles",
    ],
    "C01": [
        "column_mismatch",
        "unsized_column",
        "schedule_plan_loop",
        "pilaster_width",
        "detail_location",
        "deferred_at_grid",
    ],
    "C02": [
        "wall_layout_conflict",
        "wall_place_conflict",
        "wall_thickness_conflict",
    ],
    "B01": [
        "schedule_plan_loop",
    ],
    "B03": [
        "pier_above_grade_beam",
    ],
    "C03": [
        "column_mismatch",
        "pier_off_grid",
    ],
    "FL03": [
        "slab_recess_not_structural",
    ],
    "FL04": [
        "trench_drain_missing",
    ],
    "O01": [
        "slab_opening_conflict",
        "opening_wider_than_lintels",
    ],
}
RFI_QUESTION_DISCIPLINES = {
    "F01": [
        "structural",
        "civil",
    ],
    "F02": [
        "structural",
        "civil",
    ],
    "F03": [
        "structural",
        "civil",
    ],
    "F04": [
        "structural",
        "civil",
    ],
    "FL01": [
        "structural",
        "architectural",
    ],
    "FL02": [
        "structural",
        "architectural",
    ],
    "FL03": [
        "structural",
        "architectural",
    ],
    "FL04": [
        "structural",
        "architectural",
    ],
    "C01": [
        "structural",
        "architectural",
    ],
    "C02": [
        "structural",
        "architectural",
    ],
    "C03": [
        "structural",
    ],
    "B01": [
        "structural",
    ],
    "B02": [
        "structural",
    ],
    "B03": [
        "structural",
    ],
    "O01": [
        "structural",
        "architectural",
    ],
}
RFI_PROJECT_CHECK_TYPES = [
    "dangling_reference",
    "unscheduled_mark",
    "schedule_not_used",
    "open_item_note",
    "tag_value_conflict",
    "illegible_schedule",
    "missing_plan_level",
    "unmarked_element",
    "unsized_column",
    "twin_column_cap",
    "untagged_pile_cap",
    "missing_detail",
    "schedule_plan_loop",
    "tag_missing_length",
    "undefined_tag",
    "door_not_on_plan",
    "deferral_loop",
    "pit_depth_conflict",
    "stair_gap",
    "concrete_item_no_detail",
    "datum_conflict",
    "slab_thickness_conflict",
    "element_value_conflict",
    "level_elevation_conflict",
    "footing_top_at_slab",
    "mark_note_conflict",
    "footing_size_conflict",
    "wall_without_section",
    "wall_material_conflict",
    "slab_opening_conflict",
    "wall_layout_conflict",
    "wall_place_conflict",
    "wall_thickness_conflict",
    "footing_without_piles",
    "footing_removal_narrow",
    "slab_recess_not_structural",
    "schedule_blank_cell",
    "topping_conflict",
    "trench_drain_missing",
    "existing_wall_new_footing",
    "floor_finish_conflict",
    "parapet_not_structural",
    "section_extent_unclear",
    "wall_top_missing",
    "opening_wider_than_lintels",
    "roof_plan_missing",
    "schedule_missing",
    "base_plate_missing",
    "existing_foundation_joint",
    "design_delegated_drawn",
    "pit_base_missing",
    "expansion_joint_no_floor",
    "empty_tag",
    "pier_off_grid",
    "pier_above_grade_beam",
    "pilaster_width",
    "detail_location",
    "deferred_at_grid",
]
RFI_CUSTOM_QUESTION_IDS = [
    "Q1",
    "Q2",
    "Q3",
    "Q4",
    "Q5",
]
RFI_CUSTOM_QUESTION_CHARS = 300
