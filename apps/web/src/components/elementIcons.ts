import {
  AccessibilityIcon, AnchorIcon, ArrowDownToLineIcon, BoxIcon, BrickWallIcon, Building2Icon, CableIcon, CarIcon,
  ChartNoAxesColumnIncreasingIcon, ChevronsDownIcon, CloudRainIcon, CogIcon, Columns3Icon, ConstructionIcon, ContainerIcon,
  CornerDownRightIcon, CrosshairIcon, CylinderIcon, DoorOpenIcon, DropletsIcon, FenceIcon, FileSearchIcon,
  FileTextIcon, FlameIcon, FlagIcon, FlaskConicalIcon, GemIcon, Grid3x3Icon, GripVerticalIcon, HouseIcon, LandmarkIcon,
  LayersIcon, LayoutGridIcon, LinkIcon, MountainIcon, MoveHorizontalIcon, PackageIcon, PanelLeftIcon, PlugIcon,
  RadiationIcon, RectangleHorizontalIcon, RouteIcon, RulerIcon, Rows3Icon, ScissorsIcon, SeparatorVerticalIcon,
  ShieldIcon, SnowflakeIcon, SparklesIcon, SquareDashedBottomIcon, SquareDashedIcon, SquareDotIcon, ThermometerSnowflakeIcon,
  Trash2Icon, TreesIcon, TrendingDownIcon, TruckIcon, WavesIcon, ZapIcon, type LucideIcon,
} from "lucide-react";

/** One picture per library stage, by its number ("01".."12"). */
export const STAGE_ICONS: Record<string, LucideIcon> = {
  "01": FileTextIcon, "02": LayersIcon, "03": ArrowDownToLineIcon, "04": BoxIcon, "05": ContainerIcon,
  "06": RectangleHorizontalIcon, "07": Columns3Icon, "08": LandmarkIcon, "09": ChartNoAxesColumnIncreasingIcon,
  "10": TruckIcon, "11": GemIcon, "12": LinkIcon,
};

// First match wins, so the specific words come before the general ones ("pile caps" before "pile", "slab joints" before "slab").
const RULES: [RegExp, LucideIcon][] = [
  [/grid line/i, Grid3x3Icon], [/datum|survey/i, CrosshairIcon], [/flatness|levels? \/|elevations/i, RulerIcon],
  [/fire/i, FlameIcon], [/radiation/i, RadiationIcon], [/ground rod|grounding|transformer|generator/i, ZapIcon],
  [/freezer|cooler/i, SnowflakeIcon], [/insulat|icf/i, ThermometerSnowflakeIcon],
  [/ada|accessib/i, AccessibilityIcon], [/ramp|driveway|parking/i, CarIcon], [/dock/i, TruckIcon],
  [/cutoff/i, ScissorsIcon], [/drop panel|shear cap|capital/i, ChevronsDownIcon], [/cmu/i, BrickWallIcon],
  [/pile cap|thrust/i, BoxIcon], [/bollard/i, CylinderIcon], [/\bpits?\b|vault|depression|recess|trench/i, SquareDashedBottomIcon],
  [/anchor bolt/i, AnchorIcon], [/embed|weld plate/i, SquareDotIcon], [/channel|insert/i, GripVerticalIcon],
  [/edge angle|armor/i, ShieldIcon], [/dowel|starter|reinforc/i, Rows3Icon],
  [/waterstop|waterproof|vapor|retarder/i, DropletsIcon], [/drain|storm|culvert/i, CloudRainIcon],
  [/tank|pool|water/i, WavesIcon], [/duct bank|utility|mep|sleeve|penetration/i, CableIcon],
  [/opening|blockout|diamond|lintel/i, SquareDashedIcon],
  [/joint|pour break/i, SeparatorVerticalIcon], [/slope/i, TrendingDownIcon], [/threshold|door/i, DoorOpenIcon],
  [/pile|pier|caisson|shaft|micropile/i, ArrowDownToLineIcon],
  [/corbel|ledge|haunch|cantilever|step/i, CornerDownRightIcon],
  [/stair/i, ChartNoAxesColumnIncreasingIcon], [/crane|hoist|shoring/i, ConstructionIcon],
  [/machine|equipment|housekeeping/i, CogIcon], [/pole|sign/i, FlagIcon], [/fence|gate/i, FenceIcon],
  [/planter|screen/i, TreesIcon], [/dumpster/i, Trash2Icon], [/sidewalk|paving|curb|gutter/i, RouteIcon],
  [/joist|waffle/i, LayoutGridIcon], [/post-tension/i, CableIcon], [/balcon/i, Building2Icon], [/roof/i, HouseIcon],
  [/tilt-up|panel/i, PanelLeftIcon], [/precast/i, PackageIcon], [/mix|material|grout|shotcrete|mass concrete|lightweight|flowable/i, FlaskConicalIcon],
  [/polished|decorative|architectural|exposed/i, SparklesIcon], [/granular|capillary|\bbase\b/i, MountainIcon],
  [/mud mat|lean|working slab|topping|metal deck|composite/i, LayersIcon],
  [/wall|cmu|parapet/i, BrickWallIcon], [/column|pilaster|pedestal|boundary/i, Columns3Icon],
  [/beam|girder/i, MoveHorizontalIcon], [/typical detail|section/i, FileSearchIcon],
  [/footing|mat|raft|cap|key/i, BoxIcon], [/slab|sog/i, RectangleHorizontalIcon],
];

/** A picture for a library element, from its name; its stage's picture when no word matches (a project's own element too). */
export function elementIcon(name: string, elementId: string): LucideIcon {
  return RULES.find(([re]) => re.test(name))?.[1] ?? STAGE_ICONS[elementId.slice(3, 5)] ?? BoxIcon;
}
