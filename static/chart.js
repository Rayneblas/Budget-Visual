// The two-ring donut chart, shared by the month dashboard (index.html) and
// the statement page (statement.html).
// Needs Chart.js and static/colors.js loaded first.

// Adds up a list of numbers
function ringTotal(numbers) {
  return numbers.reduce((total, n) => total + n, 0);
}

// Whole dollars when there are no cents ("$300"), otherwise cents ("$12.50").
// Used in the chart tooltips.
function shortMoney(value) {
  const cents = Math.round(value * 100) / 100;
  return cents.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: Number.isInteger(cents) ? 0 : 2
  });
}

// ---------- Building the two donut rings ----------
//
// Both rings are drawn out of the same total (the "scale"), so they can be
// compared directly: $100 is the same length of arc on either ring.
//   scale = the biggest of: the limit, total planned, total spent
// Each ring ends with a transparent slice that fills it up to the scale.
//
// Returns { inner, outer }. Each ring is a list of slices like:
//   { value: 300, color: "#d6b16a", label: "Groceries: $300 planned" }
// A label of null means "no tooltip" (used for the transparent slices).
function buildRings(limit, categories, planned, actual) {
  const totalPlanned = ringTotal(planned);
  const totalSpent = ringTotal(actual);
  const scale = Math.max(limit, totalPlanned, totalSpent);

  const inner = []; // the plan
  const outer = []; // what was actually spent

  // Adds a slice to a ring, skipping slices of size 0
  function addSlice(ring, value, color, label) {
    if (value > 0) ring.push({ value, color, label });
  }

  // ----- Inner ring: the plan -----
  categories.forEach((name, i) => {
    addSlice(inner, planned[i], categoryColor(i),
      `${name}: ${shortMoney(planned[i])} planned`);
  });
  const unassigned = limit - totalPlanned;
  addSlice(inner, unassigned, EMPTY_COLOR, `Unassigned: ${shortMoney(unassigned)}`);
  // Whatever is left of the scale. In an over-budget month this is the
  // visible gap that shows how far past the limit spending went.
  addSlice(inner, scale - totalPlanned - Math.max(0, unassigned), TRANSPARENT, null);

  // ----- Outer ring: actual spending -----
  categories.forEach((name, i) => {
    const withinPlan = Math.min(actual[i], planned[i]);  // spent up to the plan
    const overPlan = Math.max(0, actual[i] - planned[i]); // spent beyond the plan
    addSlice(outer, withinPlan, categoryColor(i),
      `${name}: ${shortMoney(actual[i])} of ${shortMoney(planned[i])} spent`);
    addSlice(outer, overPlan, OVER_COLOR,
      `${name}: ${shortMoney(overPlan)} over plan`);
  });
  const notSpent = limit - totalSpent;
  addSlice(outer, notSpent, EMPTY_COLOR, `Not spent yet: ${shortMoney(notSpent)}`);
  addSlice(outer, scale - totalSpent - Math.max(0, notSpent), TRANSPARENT, null);

  return { inner, outer };
}

// Turns a ring (a list of slices) into a Chart.js dataset.
// Transparent slices get no border and don't pop out on hover.
function toDataset(ring) {
  const colors = ring.map(slice => slice.color);
  return {
    data: ring.map(slice => slice.value),
    backgroundColor: colors,
    hoverBackgroundColor: colors, // keep the same colors on hover
    borderColor: SLICE_BORDER, // card color, so the gaps blend in
    borderWidth: ring.map(slice => slice.color === TRANSPARENT ? 0 : 3),
    hoverOffset: ring.map(slice => slice.color === TRANSPARENT ? 0 : 6),
    sliceLabels: ring.map(slice => slice.label) // our own field, read by the tooltip
  };
}

// Both rings as Chart.js datasets.
// Chart.js draws the first dataset on the outside, so actual goes first.
function ringDatasets(rings) {
  return [toDataset(rings.outer), toDataset(rings.inner)];
}

// Draws the two-ring chart on a <canvas> and returns it.
// extraOptions are added to the Chart.js options, e.g. { animation: false }.
function createRingsChart(canvas, rings, extraOptions = {}) {
  return new Chart(canvas, {
    type: "doughnut",
    data: { datasets: ringDatasets(rings) },
    options: {
      cutout: "58%",
      plugins: {
        legend: { display: false }, // the table next to the chart acts as the legend
        tooltip: {
          // Each ring has its own slices, so each dataset carries its own
          // tooltip text in sliceLabels. Transparent slices have none
          // (null), and this filter hides their tooltip.
          filter: item => item.dataset.sliceLabels[item.dataIndex] !== null,
          callbacks: {
            title: () => "",
            label: ctx => ctx.dataset.sliceLabels[ctx.dataIndex]
          }
        }
      },
      ...extraOptions
    }
  });
}
