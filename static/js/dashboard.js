// Dashboard charts. One color per chart, since each chart shows one thing.
// The numbers are also in a table under each chart.
(function () {
  var data = JSON.parse(document.getElementById("chart-data").textContent);
  var css = getComputedStyle(document.documentElement);
  var blue = css.getPropertyValue("--blue").trim() || "#3b5bfd";
  var line = css.getPropertyValue("--line").trim() || "#e8e8ec";
  var muted = css.getPropertyValue("--muted").trim() || "#6b6f76";
  var text = css.getPropertyValue("--text-2").trim() || "#3f4248";

  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = muted;
  Chart.defaults.animation = false;

  // Writes the number at the end of each bar, in the normal text color.
  var barValues = {
    id: "barValues",
    afterDatasetsDraw: function (chart) {
      if (chart.config.type !== "bar") return;
      var ctx = chart.ctx;
      ctx.save();
      ctx.fillStyle = text;
      ctx.font = "500 12px " + Chart.defaults.font.family;
      ctx.textBaseline = "middle";
      chart.getDatasetMeta(0).data.forEach(function (bar, i) {
        ctx.fillText(chart.data.datasets[0].data[i].toLocaleString(), bar.x + 6, bar.y);
      });
      ctx.restore();
    }
  };

  // Long names get cut off on phones, so shorten them there. The tooltip and table show the full name.
  function shortLabel(value) {
    var label = this.getLabelForValue(value);
    return this.chart.width < 480 && label.length > 18 ? label.slice(0, 17).trim() + "…" : label;
  }

  var tooltip = {
    backgroundColor: "#17181c", padding: 10, cornerRadius: 8, displayColors: false,
    callbacks: { label: function (item) { return item.parsed[item.chart.config.type === "bar" ? "x" : "y"].toLocaleString(); } }
  };

  Object.keys(data).forEach(function (id) {
    var canvas = document.getElementById("c-" + id);
    if (!canvas) return;
    var d = data[id];

    if (d.kind === "bar") {
      new Chart(canvas, {
        type: "bar",
        data: { labels: d.labels, datasets: [{ data: d.values, backgroundColor: blue, hoverBackgroundColor: css.getPropertyValue("--blue-2").trim(),
          maxBarThickness: 20, borderRadius: 4, borderSkipped: "start" }] },
        options: {
          indexAxis: "y", maintainAspectRatio: false,
          layout: { padding: { right: 48 } },
          plugins: { legend: { display: false }, tooltip: tooltip },
          scales: {
            x: { beginAtZero: true, grid: { color: line }, border: { display: false }, ticks: { precision: 0 } },
            y: { grid: { display: false }, border: { color: line }, ticks: { color: text, autoSkip: false, callback: shortLabel } }
          }
        },
        plugins: [barValues]
      });
    } else {
      new Chart(canvas, {
        type: "line",
        data: { labels: d.labels, datasets: [{ data: d.values, borderColor: blue, borderWidth: 2, backgroundColor: blue + "1a",
          fill: true, tension: 0, pointRadius: 0, pointHoverRadius: 5, pointHoverBorderWidth: 2,
          pointHoverBorderColor: "#fff", pointHoverBackgroundColor: blue, borderCapStyle: "round", borderJoinStyle: "round" }] },
        options: {
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: { legend: { display: false }, tooltip: tooltip },
          scales: {
            x: { grid: { display: false }, border: { color: line }, ticks: { maxTicksLimit: 6, maxRotation: 0 } },
            y: { beginAtZero: true, grid: { color: line }, border: { display: false }, ticks: { precision: 0 }, suggestedMax: 4 }
          }
        }
      });
    }
  });
})();
