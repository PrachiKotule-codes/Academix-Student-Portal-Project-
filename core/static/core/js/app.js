// Academix small interactions: animated counters + add-question rows
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-count]').forEach(function (el) {
    var target = parseFloat(el.dataset.count), start = null;
    function step(ts) {
      if (!start) start = ts;
      var p = Math.min((ts - start) / 900, 1);
      el.textContent = Math.round(target * p);
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  });

  var addBtn = document.getElementById('add-question');
  if (addBtn) {
    addBtn.addEventListener('click', function () {
      var total = document.getElementById('id_questions-TOTAL_FORMS');
      var container = document.getElementById('question-forms');
      var empty = document.getElementById('empty-question-form');
      var html = empty.innerHTML.replace(/__prefix__/g, total.value);
      var div = document.createElement('div');
      div.innerHTML = html;
      container.appendChild(div.firstElementChild);
      total.value = parseInt(total.value) + 1;
      updateTotalMarks();
    });
  }

  function updateTotalMarks() {
    var sum = 0;
    document.querySelectorAll('input[name$="-max_marks"]').forEach(function (i) {
      sum += parseFloat(i.value) || 0;
    });
    var el = document.getElementById('total-marks');
    if (el) el.textContent = sum;
  }
  document.addEventListener('input', function (e) {
    if (e.target.name && e.target.name.endsWith('-max_marks')) updateTotalMarks();
  });
  updateTotalMarks();
});
