
$(function() {
    "use strict";

//sidebar menu js
$.sidebarMenu($('.sidebar-menu'));

// === toggle-menu js (edge tab / legacy)
$(document).on("click", ".toggle-menu", function(e) {
        e.preventDefault();
        $("#wrapper").toggleClass("toggled");
    });

// === Mobile: Close sidebar when clicking overlay
$(".overlay").on("click", function(e) {
        e.preventDefault();
        $("#wrapper").removeClass("toggled");
    });

// === Mobile: Close sidebar when clicking on a menu link (on small screens)
$(window).on('resize load', function() {
    if ($(window).width() <= 1024) {
        $(".sidebar-menu li a").on("click", function(e) {
            // Don't close if it's a submenu parent
            var checkElement = $(this).next();
            if (!checkElement.is('.sidebar-submenu')) {
                // Close sidebar after a short delay to allow navigation
                setTimeout(function() {
                    $("#wrapper").removeClass("toggled");
                }, 200);
            }
        });
    }
});

// === sidebar menu activation js
$(function() {
        for (var i = window.location, o = $(".sidebar-menu a").filter(function() {
            return this.href == i;
        }).addClass("active").parent().addClass("active"); ;) {
            if (!o.is("li")) break;
            o = o.parent().addClass("in").parent().addClass("active");
        }
    });

/* Back To Top */
$(document).ready(function(){
    $(window).on("scroll", function(){
        if ($(this).scrollTop() > 300) {
            $('.back-to-top').fadeIn();
        } else {
            $('.back-to-top').fadeOut();
        }
    });

    $('.back-to-top').on("click", function(){
        $("html, body").animate({ scrollTop: 0 }, 600);
        return false;
    });
});

$(function () {
  $('[data-toggle="popover"]').popover();
});

$(function () {
  $('[data-toggle="tooltip"]').tooltip();
});

});

/* Documents table/card layout — respects profile preference */
$(function () {
  var CARD_ROLES = ["select", "id", "title", "badge", "meta"];

  function getDocumentsLayout() {
    var fromBody = (document.body.getAttribute("data-documents-layout") || "").toLowerCase();
    if (fromBody === "card" || fromBody === "table") return fromBody;
    return "table";
  }

  function syncLayoutControls(layout) {
    $(".documents-layout-toggle")
      .attr("data-layout", layout)
      .toggleClass("is-cards", layout === "card");
    $(".documents-layout-option").removeClass("active").attr("aria-pressed", "false");
    $('.documents-layout-option[data-layout="' + layout + '"]')
      .addClass("active")
      .attr("aria-pressed", "true");
    $('input[name="documents_layout"][type="hidden"]').val(layout);
    $('input[name="documents_layout"][type="radio"]').each(function () {
      this.checked = this.value === layout;
    });
  }

  function setDocumentsLayout(layout) {
    layout = layout === "card" ? "card" : "table";
    document.body.setAttribute("data-documents-layout", layout);
    document.body.classList.remove("documents-layout-table", "documents-layout-card");
    document.body.classList.add("documents-layout-" + layout);
    syncLayoutControls(layout);
    enhanceTables();
  }

  function shortenLabel(label) {
    var map = {
      "forwarded by": "From",
      "created by": "From",
      "created date": "Created",
      "deadline": "Due",
      "recipient": "To",
      "recipients": "To",
      "document name": "Document",
      "tracking no.": "Tracking",
      "tracking no": "Tracking"
    };
    var key = (label || "").toLowerCase().trim().replace(/\s+/g, " ");
    return map[key] || label;
  }

  function classify(label) {
    var l = (label || "").toLowerCase();
    if (!l) return "select";
    if (/tracking/.test(l)) return "id";
    if (/document\s*name|title|^name$/.test(l)) return "title";
    if (/priority|status|workflow/.test(l)) return "badge";
    return "meta";
  }

  function mergeBadges($tr) {
    var $badges = $tr.children('td[data-card="badge"]').not(".doc-card-badge-row");
    if ($badges.length <= 1) return;
    if ($tr.children("td.doc-card-badge-row").length) return;

    // Clone badge chips so table cells keep their original HTML for round-trips.
    var $row = $('<td class="doc-card-badge doc-card-badge-row" data-card="badge" data-label=""></td>');
    $badges.each(function () {
      var $cell = $(this);
      var $clone = $cell.clone();
      $clone.find(".priority-tooltip, .workflow-info").remove();
      $row.append($clone.contents());
      $cell.addClass("doc-card-badge-source");
    });
    var $after = $tr.children('td[data-card="id"]').first();
    if (!$after.length) $after = $tr.children('td[data-card="title"]').first();
    if ($after.length) $after.after($row);
    else $tr.append($row);
  }

  function unmergeBadges($tr) {
    $tr.children("td.doc-card-badge-row").remove();
    $tr.children("td.doc-card-badge-source").removeClass("doc-card-badge-source");
  }

  function polishMeta($td) {
    $td.find("br").replaceWith(' <span class="doc-card-sep">·</span> ');
    $td.find(".priority-tooltip, .workflow-info").remove();
    $td.find(".recipient-info").each(function () {
      var t = $(this).text().replace(/\s+/g, " ").trim()
        .replace(/^[-–—|·•]\s*/, "")
        .replace(/\s*[-–—|·•]$/, "")
        .trim();
      if (!t) $(this).remove();
      else $(this).text(t);
    });
  }

  function setPriorityAttr($tr) {
    if ($tr.attr("data-priority")) return;
    var text = ($tr.find(".priority-badge, .badge").first().text() || "").toLowerCase();
    if (/overdue/.test(text)) $tr.attr("data-priority", "overdue");
    else if (/high/.test(text)) $tr.attr("data-priority", "high");
    else if (/medium/.test(text)) $tr.attr("data-priority", "medium");
    else if (/low/.test(text)) $tr.attr("data-priority", "low");
  }

  function enhanceTables() {
    var useCards = getDocumentsLayout() === "card";

    $(".table-responsive").each(function () {
      var $wrap = $(this);
      $wrap.addClass("table-cards");
      $wrap.toggleClass("is-card-view", useCards);

      $wrap.find("table").each(function () {
        var $table = $(this);
        var headers = $table.find("thead th").map(function () {
          return $(this).text().trim();
        }).get();

        $table.find("tbody tr").each(function () {
          var $tr = $(this);
          // Restore canonical cells before classifying so header indices stay aligned.
          unmergeBadges($tr);

          var $cells = $tr.children("td");
          if ($cells.length === 1 && $cells.first().attr("colspan")) {
            $tr.addClass("doc-card-empty");
            return;
          }

          $tr.addClass("doc-card");
          setPriorityAttr($tr);

          $cells.each(function (i) {
            var label = headers[i] || "";
            var role = classify(label);
            this.setAttribute("data-label", shortenLabel(label));
            this.setAttribute("data-card", role);
            CARD_ROLES.forEach(function (r) {
              this.classList.remove("doc-card-" + r);
            }, this);
            this.classList.add("doc-card-" + role);
            if (role === "meta" && !this.getAttribute("data-card-polished")) {
              polishMeta($(this));
              this.setAttribute("data-card-polished", "1");
            }
          });

          if (useCards) mergeBadges($tr);
        });
      });
    });
  }

  function saveDocumentsLayout(layout) {
    var token = $('meta[name="csrf-token"]').attr("content")
      || $('input[name="csrfmiddlewaretoken"]').first().val()
      || "";
    return $.ajax({
      url: "/profile/documents-layout/",
      method: "POST",
      data: { layout: layout, csrfmiddlewaretoken: token }
    });
  }

  $(document).on("click", ".documents-layout-option", function (e) {
    e.preventDefault();
    var layout = $(this).data("layout") === "card" ? "card" : "table";
    if (layout === getDocumentsLayout()) return;
    setDocumentsLayout(layout);
    saveDocumentsLayout(layout).fail(function () {
      console.warn("Could not save documents layout preference");
    });
  });

  syncLayoutControls(getDocumentsLayout());
  enhanceTables();
  var resizeTimer;
  $(window).on("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(enhanceTables, 150);
  });
});

/* Shared filter panel toggle — pages may still bind #filterToggle themselves;
   this only ensures the reset control stays visible when the panel is open. */
$(function () {
  $(document).on("click", "#filterToggle", function () {
    window.setTimeout(function () {
      var $panel = $("#filterPanel");
      if ($panel.is(":visible")) {
        $panel.find(".filter-reset").show();
      }
    }, 350);
  });
});

/* Mobile topbar: close one dropdown when opening another */
$(function () {
  $(document).on("show.bs.dropdown", ".right-nav-link .nav-item", function () {
    $(".right-nav-link .nav-item.show").not(this).each(function () {
      var $toggle = $(this).children('[data-toggle="dropdown"]');
      if ($toggle.length && typeof $toggle.dropdown === "function") {
        $toggle.dropdown("hide");
      } else {
        $(this).removeClass("show");
        $(this).children(".dropdown-menu").removeClass("show");
      }
    });
  });
});

/* Color theme (light / dark) — remembered on the user profile */
$(function () {
  function getTheme() {
    var fromHtml = (document.documentElement.getAttribute("data-theme") || "").toLowerCase();
    if (fromHtml === "dark" || fromHtml === "light") return fromHtml;
    var fromBody = (document.body.getAttribute("data-theme-pref") || "").toLowerCase();
    if (fromBody === "dark" || fromBody === "light") return fromBody;
    return "light";
  }

  function applyTheme(theme) {
    theme = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", theme);
    document.body.setAttribute("data-theme-pref", theme);
    document.body.classList.remove("theme-light", "theme-dark");
    document.body.classList.add("theme-" + theme);

    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#0f1419" : "#2b6cb0");

    $(".theme-toggle")
      .attr("data-theme-pref", theme)
      .toggleClass("is-dark", theme === "dark");
    $(".theme-toggle__option").removeClass("active").attr("aria-pressed", "false");
    $('.theme-toggle__option[data-theme="' + theme + '"]')
      .addClass("active")
      .attr("aria-pressed", "true");
    $('input[name="theme"][type="hidden"]').val(theme);
  }

  function saveTheme(theme) {
    var token = $('meta[name="csrf-token"]').attr("content")
      || $('input[name="csrfmiddlewaretoken"]').first().val()
      || "";
    return $.ajax({
      url: "/profile/theme/",
      method: "POST",
      data: { theme: theme, csrfmiddlewaretoken: token }
    });
  }

  $(document).on("click", ".theme-toggle__option", function (e) {
    e.preventDefault();
    var theme = $(this).data("theme") === "dark" ? "dark" : "light";
    if (theme === getTheme()) return;
    applyTheme(theme);
    saveTheme(theme).fail(function () {
      console.warn("Could not save theme preference");
    });
  });

  applyTheme(getTheme());
});
