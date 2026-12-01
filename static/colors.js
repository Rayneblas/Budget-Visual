// Chart colors shared by every page (dashboard, setup preview and the login
// page's sample chart), so a category keeps the same color everywhere.
// The 1st category gets the 1st color, the 2nd gets the 2nd, and so on.
// After 7 categories the colors repeat.
//
// Soft, natural tones to match static/theme.css. None of them are red:
// rosewood (OVER_COLOR) only ever means overspending.
//                          moss       honey      mist blue  lavender   apricot    fern       taupe
const CATEGORY_COLORS = ["#6f8f62", "#d6b16a", "#8fa6ad", "#a99bb5", "#dcae8f", "#a8bc8f", "#a08a76"];

// Rosewood, used only for money spent beyond a category's plan
const OVER_COLOR = "#b4503f";

// Parchment for the part of a chart that isn't a category
// ("Not spent yet" on the dashboard, "Unassigned" on both pages)
const EMPTY_COLOR = "#ece4d6";

// The thin gaps between donut slices: the card color (--card in theme.css),
// so the gaps blend into the card behind the chart
const SLICE_BORDER = "#fffdf9";

// Fully see-through, for the padding slices that make both rings the same scale
const TRANSPARENT = "rgba(0, 0, 0, 0)";

// Color for the category at position i (counting from 0)
function categoryColor(i) {
  return CATEGORY_COLORS[i % CATEGORY_COLORS.length];
}
