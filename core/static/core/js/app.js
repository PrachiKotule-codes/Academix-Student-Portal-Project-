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

/* ============================================================
   Academix upgrade interactions (Rohan — interface module)
   Dark mode · Ctrl+G search · live table filter · confirm
   before publish/unpublish · button loading · mobile nav
   ============================================================ */
(function () {
  'use strict';

  /* ---- dark mode: saved choice wins, else follow the device ---- */
  var THEME_KEY = 'academix-theme';
  function savedTheme() {
    try { return localStorage.getItem(THEME_KEY); } catch (e) { return null; }
  }
  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    var btn = document.querySelector('.theme-toggle');
    if (btn) {
      btn.setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
      btn.title = theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode';
    }
  }
  var initial = savedTheme();
  if (initial !== 'dark' && initial !== 'light') {
    initial = window.matchMedia &&
      window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  applyTheme(initial);

  document.addEventListener('DOMContentLoaded', function () {
    applyTheme(document.documentElement.getAttribute('data-theme') || initial);

    var toggle = document.querySelector('.theme-toggle');
    if (toggle) {
      toggle.addEventListener('click', function () {
        var next = document.documentElement.getAttribute('data-theme') === 'dark'
          ? 'light' : 'dark';
        applyTheme(next);
        try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* private mode */ }
      });
    }

    /* ---- Ctrl+G / Cmd+G focuses the top search (as the hint says) ---- */
    document.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'g') {
        var input = document.querySelector('.top-search input');
        if (input) { e.preventDefault(); input.focus(); input.select(); }
      }
      if (e.key === 'Escape') {
        var nav = document.getElementById('nav-toggle');
        if (nav && nav.checked) nav.checked = false;
      }
    });

    /* ---- close the mobile sidebar after picking a page ---- */
    var navToggle = document.getElementById('nav-toggle');
    document.querySelectorAll('.sidebar a.nav-link').forEach(function (link) {
      link.addEventListener('click', function () {
        if (window.innerWidth <= 900 && navToggle) navToggle.checked = false;
      });
    });

    /* ---- live filter for tables marked data-filter-table ----
       Typing in the page search box filters rows instantly;
       the server-side Filter/Search button still works as before. */
    document.querySelectorAll('table[data-filter-table]').forEach(function (table) {
      var panel = table.closest('.panel') || document;
      var input = panel.querySelector('.search-field input[name="q"]');
      if (!input) return;
      var rows = Array.prototype.slice.call(table.querySelectorAll('tbody tr'))
        .filter(function (row) { return !row.querySelector('.empty'); });
      if (!rows.length) return;
      var emptyRow = document.createElement('tr');
      emptyRow.className = 'filter-empty';
      emptyRow.hidden = true;
      emptyRow.innerHTML = '<td colspan="' +
        table.querySelectorAll('thead th').length +
        '">No rows match your search.</td>';
      table.querySelector('tbody').appendChild(emptyRow);
      input.addEventListener('input', function () {
        var q = input.value.trim().toLowerCase(), visible = 0;
        rows.forEach(function (row) {
          var show = !q || row.textContent.toLowerCase().indexOf(q) !== -1;
          row.hidden = !show;
          if (show) visible += 1;
        });
        emptyRow.hidden = visible !== 0;
      });
    });

    /* ---- confirm before publish / unpublish (data-confirm) ---- */
    document.querySelectorAll('form[data-confirm]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        if (!window.confirm(form.getAttribute('data-confirm'))) {
          e.preventDefault();
        }
      });
    });

    /* ---- loading state + double-submit protection ---- */
    document.querySelectorAll('form[method="post"]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        if (e.defaultPrevented) return; /* confirm was cancelled */
        if (form.dataset.submitting === '1') { e.preventDefault(); return; }
        form.dataset.submitting = '1';
        var btn = form.querySelector(
          'button[type="submit"].btn-primary-x, button[type="submit"].btn-ghost');
        if (btn) {
          btn.classList.add('is-loading');
          btn.setAttribute('aria-busy', 'true');
          window.setTimeout(function () { btn.disabled = true; }, 0);
        }
        /* Safety: never leave a button stuck if navigation is cancelled. */
        window.setTimeout(function () {
          form.dataset.submitting = '';
          if (btn) { btn.classList.remove('is-loading'); btn.disabled = false; }
        }, 8000);
      });
    });

    /* ---- animated counters respect reduced-motion ---- */
    if (window.matchMedia &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      document.querySelectorAll('[data-count]').forEach(function (el) {
        el.textContent = Math.round(parseFloat(el.dataset.count) || 0);
      });
    }
  });
})();

/* ---- sortable columns for tracker / students tables ---- */
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('table[data-filter-table]').forEach(function (table) {
    var headers = table.querySelectorAll('thead th');
    headers.forEach(function (th, index) {
      if (!th.textContent.trim()) return; /* skip action column */
      th.classList.add('sortable');
      th.title = 'Click to sort';
      th.addEventListener('click', function () {
        var ascending = th.getAttribute('aria-sort') !== 'ascending';
        headers.forEach(function (h) { h.removeAttribute('aria-sort'); });
        th.setAttribute('aria-sort', ascending ? 'ascending' : 'descending');
        var tbody = table.querySelector('tbody');
        var rows = Array.prototype.slice.call(tbody.querySelectorAll('tr'))
          .filter(function (row) {
            return !row.querySelector('.empty') &&
                   !row.classList.contains('filter-empty');
          });
        rows.sort(function (a, b) {
          var av = a.children[index].textContent.trim();
          var bv = b.children[index].textContent.trim();
          var an = parseFloat(av), bn = parseFloat(bv);
          var cmp = (!isNaN(an) && !isNaN(bn) && /^[\d.,%+-]+$/.test(av))
            ? an - bn : av.localeCompare(bv);
          return ascending ? cmp : -cmp;
        });
        rows.forEach(function (row) { tbody.appendChild(row); });
      });
    });
  });
});

/* ============================================================
   Word count · filter chips · live search for card lists
   (Rohan — interface module)
   - textarea[data-word-count] updates the element marked
     data-word-count-for="<textarea id>" as the student types.
   - button[data-filter-chip] with data-target="<selector>"
     and data-filter="<value>" shows only the items inside the
     target whose data-filter-item contains that value
     (space-separated values allowed; "all" shows everything).
   - input[data-search-input] with data-target="<selector>"
     filters [data-search-item] cards/sections by their text.
   An element marked data-filter-empty / data-search-empty
   inside the target is shown when nothing matches.
   ============================================================ */
document.addEventListener('DOMContentLoaded', function () {
  'use strict';

  /* ---- live word count under answer boxes ---- */
  document.querySelectorAll('textarea[data-word-count]').forEach(function (area) {
    var label = area.id
      ? document.querySelector('[data-word-count-for="' + area.id + '"]')
      : null;
    if (!label) return;
    function update() {
      var text = area.value.trim();
      var words = text ? text.split(/\s+/).length : 0;
      label.textContent = words + (words === 1 ? ' word' : ' words');
    }
    area.addEventListener('input', update);
    update(); /* count any saved draft already in the box */
  });

  /* ---- filter chips (doubts, resources) ---- */
  document.querySelectorAll('button[data-filter-chip]').forEach(function (chip) {
    chip.addEventListener('click', function () {
      var target = document.querySelector(chip.getAttribute('data-target') || '');
      if (!target) return;
      var filter = chip.getAttribute('data-filter') || 'all';
      /* only one active chip per target group */
      document.querySelectorAll('button[data-filter-chip]').forEach(function (other) {
        if (other.getAttribute('data-target') === chip.getAttribute('data-target')) {
          other.classList.toggle('is-active', other === chip);
          other.setAttribute('aria-pressed', other === chip ? 'true' : 'false');
        }
      });
      var visible = 0;
      target.querySelectorAll('[data-filter-item]').forEach(function (item) {
        var values = (item.getAttribute('data-filter-item') || '').split(/\s+/);
        var show = filter === 'all' || values.indexOf(filter) !== -1;
        item.hidden = !show;
        if (show) visible += 1;
      });
      var empty = target.querySelector('[data-filter-empty]');
      if (empty) empty.hidden = visible !== 0;
    });
  });

  /* ---- live search for card / section lists (classes, help) ---- */
  document.querySelectorAll('input[data-search-input]').forEach(function (input) {
    var target = document.querySelector(input.getAttribute('data-target') || '');
    if (!target) return;
    var items = target.querySelectorAll('[data-search-item]');
    if (!items.length) return;
    var empty = target.querySelector('[data-search-empty]');
    input.addEventListener('input', function () {
      var q = input.value.trim().toLowerCase(), visible = 0;
      items.forEach(function (item) {
        var show = !q || item.textContent.toLowerCase().indexOf(q) !== -1;
        item.hidden = !show;
        if (show) visible += 1;
      });
      if (empty) empty.hidden = visible !== 0;
    });
  });
});
