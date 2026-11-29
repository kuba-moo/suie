"""Web UI generator for displaying patches"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import List, Dict, Optional
from jinja2 import Template


logger = logging.getLogger(__name__)

# Base URL for Sashiko patchset links, used when config doesn't set one
DEFAULT_SASHIKO_URL = "https://sashiko.dev/#/patchset/"


class UIGenerator:
    """Generates a static HTML page with interactive JavaScript"""

    def __init__(self, output_path: str, hide_inactive_default: bool = True,
                 expected_checks: Optional[List[str]] = None,
                 tracking_scripts: Optional[List[str]] = None,
                 sashiko_url: str = DEFAULT_SASHIKO_URL,
                 scores_path: Optional[str] = None):
        """
        Initialize the UI generator

        Args:
            output_path: Path where HTML file should be written
            hide_inactive_default: Whether to hide inactive series by default
            expected_checks: List of expected check names
            tracking_scripts: List of tracking script HTML strings to insert in <head>
            sashiko_url: Base URL for Sashiko patchset links, the message ID is
                appended to it. Set to empty to hide the links.
            scores_path: Path where the machine readable score file should be
                written, defaults to scores.json next to the HTML
        """
        self.output_path = output_path
        self.hide_inactive_default = hide_inactive_default
        self.expected_checks = expected_checks or []
        self.tracking_scripts = tracking_scripts or []
        self.sashiko_url = sashiko_url
        self.scores_path = scores_path or os.path.join(
            os.path.dirname(output_path), "scores.json")

    def generate(self, series_scores: List[Dict], delegates: List[str],
                 maintainers_filter: Optional[List[str]] = None):
        """
        Generate the HTML UI

        Args:
            series_scores: List of series with scores and metadata
            delegates: List of possible delegates for filtering
            maintainers_filter: Titles of the MAINTAINERS entries the user
                can filter on, the filter is not offered if empty
        """
        # Collect unique tree designations from series
        tree_designations = set()
        for series in series_scores:
            if series.get('tree_designation'):
                tree_designations.add(series['tree_designation'])

        # Prepare data for template
        template_data = {
            'series_list': series_scores,
            'delegates': delegates,
            'maintainers_filter': maintainers_filter or [],
            'tree_designations': sorted(tree_designations),
            'hide_inactive_default': self.hide_inactive_default,
            'expected_checks': self.expected_checks,
            'sashiko_url': self.sashiko_url,
            'generated_at': datetime.now(timezone.utc).isoformat()
        }

        # Generate HTML
        html = self._render_template(template_data)

        # Ensure output directory exists
        os.makedirs(os.path.dirname(self.output_path), exist_ok=True)

        # Write to file
        with open(self.output_path, 'w', encoding='utf-8') as f:
            f.write(html)

        logger.info("Generated UI at %s", self.output_path)

    def generate_scores(self, series_scores: List[Dict]):
        """
        Write the machine readable score file

        The score is the UTC time at which the series reaches a zero score.
        Series which are already due carry a timestamp in the past.

        This is the machine score, not the one the UI counts down to in the
        Score column. The consumer gates the release of CI results on the
        quality of the submission and of the author's past work, so the
        scoring function does not charge it for delays which only mean a
        person should look elsewhere for now, such as a live comment thread.
        The two timestamps therefore differ for such a series.

        The file is fetched by other services, so it is kept small: no
        whitespace, and the scores hang directly off the two indexes
        rather than off a record repeating what the key already says.

        Args:
            series_scores: List of series with scores and metadata
        """
        by_series_id = {}
        by_message_id = {}

        for series in series_scores:
            score = series.get("machine_score_zero_at")
            if not score:
                continue

            by_series_id[str(series["id"])] = score
            if series.get("msgid"):
                by_message_id[series["msgid"]] = score

        data = {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "by_series_id": by_series_id,
            "by_message_id": by_message_id,
        }

        directory = os.path.dirname(self.scores_path)
        if directory:
            os.makedirs(directory, exist_ok=True)

        with open(self.scores_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, separators=(',', ':'), sort_keys=True)

        logger.info("Generated scores at %s", self.scores_path)

    def _render_template(self, data: Dict) -> str:
        """Render the HTML template"""
        template = Template(HTML_TEMPLATE)
        data['tracking_scripts'] = self.tracking_scripts
        data['theme_css'] = THEME_CSS
        data['tip_css'] = TIP_CSS
        data['tip_js'] = TIP_JS
        return template.render(**data)


# Color palette, shared by the review queue and the stats page. The media
# query is not redundant with the attribute selector: it covers the first
# visit, before anyone has touched the toggle and stamped a data-theme onto
# the document.
THEME_CSS = """        :root {
            /* Light mode colors */
            --bg-primary: #ffffff;
            --bg-secondary: #f6f8fa;
            --bg-hover: #f6f8fa;
            --text-primary: #24292e;
            --text-secondary: #586069;
            --text-link: #0366d6;
            --border-color: #e1e4e8;
            --border-input: #d1d5da;
            --shadow: rgba(0,0,0,0.1);
        }

        [data-theme="dark"] {
            /* Dark mode colors */
            --bg-primary: #0d1117;
            --bg-secondary: #161b22;
            --bg-hover: #1c2128;
            --text-primary: #c9d1d9;
            --text-secondary: #8b949e;
            --text-link: #58a6ff;
            --border-color: #30363d;
            --border-input: #30363d;
            --shadow: rgba(0,0,0,0.3);
        }

        @media (prefers-color-scheme: dark) {
            :root:not([data-theme="light"]) {
                --bg-primary: #0d1117;
                --bg-secondary: #161b22;
                --bg-hover: #1c2128;
                --text-primary: #c9d1d9;
                --text-secondary: #8b949e;
                --text-link: #58a6ff;
                --border-color: #30363d;
                --border-input: #30363d;
                --shadow: rgba(0,0,0,0.3);
            }
        }"""


# Touch screens have no hover, so tooltips are out of reach there. Elements
# whose tooltip says something the page does not, marked with the tip
# class, show it in a bubble on tap instead. Shared by both pages.
TIP_CSS = """        .tip-bubble {
            position: absolute;
            z-index: 20;
            max-width: min(320px, calc(100vw - 16px));
            padding: 6px 10px;
            border-radius: 6px;
            background: var(--text-primary);
            color: var(--bg-primary);
            font-size: 13px;
            box-shadow: 0 4px 12px var(--shadow);
        }

        /* iOS only delivers taps to a document listener for elements
         * that look clickable */
        @media (hover: none) {
            .tip {
                cursor: pointer;
            }
        }"""

TIP_JS = """        (() => {
            // Decided per tap rather than with a (hover: none) query, some
            // phones claim to hover because they support a stylus
            let touchTap = false;
            let bubble = null;
            let shownFor = null;

            function hideTip() {
                if (bubble) {
                    bubble.remove();
                }
                bubble = null;
                shownFor = null;
            }

            document.addEventListener('pointerdown', (e) => {
                touchTap = e.pointerType !== 'mouse';
            }, true);

            // Capture phase, so the tap does not also expand the series
            document.addEventListener('click', (e) => {
                const target = e.target.closest('.tip');
                const again = target && target === shownFor;

                hideTip();
                if (!touchTap || !target || !target.title) {
                    return;
                }
                e.stopPropagation();
                e.preventDefault();
                if (again) {
                    return;
                }

                bubble = document.createElement('div');
                bubble.className = 'tip-bubble';
                bubble.textContent = target.title;
                document.body.appendChild(bubble);
                shownFor = target;

                const rect = target.getBoundingClientRect();
                const width = bubble.offsetWidth;
                const height = bubble.offsetHeight;
                const left = Math.max(8, Math.min(rect.left,
                    document.documentElement.clientWidth - width - 8));
                const below = rect.bottom + 6 + height <= window.innerHeight;
                const top = below ? rect.bottom + 6 : rect.top - height - 6;

                bubble.style.left = `${left + window.scrollX}px`;
                bubble.style.top = `${top + window.scrollY}px`;
            }, true);

            window.addEventListener('scroll', hideTip, {passive: true});
            window.addEventListener('resize', hideTip);
        })();"""


# HTML template with embedded JavaScript
HTML_TEMPLATE = """<!DOCTYPE html>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Suie - Patch Review Queue</title>
    <link rel="icon" type="image/png" href="suie.png">
    {% for script in tracking_scripts %}
    {{ script | safe }}
    {% endfor %}
    <style>
{{ theme_css | safe }}

{{ tip_css | safe }}

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            font-size: 14px;
            line-height: 1.5;
            color: var(--text-primary);
            background-color: var(--bg-secondary);
            padding: 20px;
            transition: background-color 0.3s ease, color 0.3s ease;
        }

        .container {
            max-width: 1800px;
            margin: 0 auto;
        }

        header {
            background: var(--bg-primary);
            padding: 20px;
            margin-bottom: 20px;
            border-radius: 6px;
            box-shadow: 0 1px 3px var(--shadow);
        }

        /* Title on the left, stats on the right, stats drop to their own
         * line when the two no longer fit side by side */
        .header-top {
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
        }

        .header-right {
            display: flex;
            align-items: center;
            gap: 10px;
        }

        h1 {
            font-size: 24px;
            display: flex;
            align-items: center;
            gap: 10px;
        }

        h1 img {
            height: 1.2em;
            width: auto;
            vertical-align: middle;
        }

        .controls {
            display: flex;
            gap: 15px;
            flex-wrap: wrap;
            align-items: center;
            margin-top: 15px;
        }

        .controls > .fold-all.first {
            order: -1;
        }

        .controls > .folded,
        #filters-unfold[hidden] {
            display: none;
        }

        #filters-unfold {
            white-space: nowrap;
        }

        .control-group {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        label {
            font-weight: 500;
        }

        select, input[type="checkbox"] {
            padding: 6px 10px;
            border: 1px solid var(--border-input);
            border-radius: 6px;
            background: var(--bg-primary);
            color: var(--text-primary);
        }

        input[type="checkbox"] {
            width: 18px;
            height: 18px;
            cursor: pointer;
        }

        button {
            padding: 6px 12px;
            border: 1px solid var(--border-input);
            border-radius: 6px;
            background: var(--bg-primary);
            color: var(--text-primary);
            cursor: pointer;
            font-size: 13px;
            transition: opacity 0.2s;
        }

        button:hover {
            opacity: 0.8;
        }

        .maint-filter {
            position: relative;
        }

        #maint-filter-toggle {
            display: flex;
            align-items: center;
            gap: 4px;
            padding: 6px 8px;
        }

        #maint-filter-toggle svg {
            width: 16px;
            height: 16px;
        }

        #maint-filter-toggle.active,
        #filters-unfold.active {
            background: var(--text-link);
            border-color: var(--text-link);
            color: var(--bg-primary);
        }

        .maint-filter-panel {
            position: absolute;
            top: 100%;
            left: 0;
            z-index: 10;
            margin-top: 4px;
            width: 420px;
            max-width: 90vw;
            padding: 10px;
            display: flex;
            flex-direction: column;
            gap: 8px;
            background: var(--bg-primary);
            border: 1px solid var(--border-color);
            border-radius: 6px;
            box-shadow: 0 4px 12px var(--shadow);
        }

        .maint-filter-panel[hidden],
        .maint-filter-list label[hidden] {
            display: none;
        }

        .maint-filter-panel label {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        #maint-filter-search {
            padding: 6px 10px;
            border: 1px solid var(--border-input);
            border-radius: 6px;
            background: var(--bg-primary);
            color: var(--text-primary);
        }

        .maint-filter-list {
            max-height: 60vh;
            overflow-y: auto;
            border-top: 1px solid var(--border-color);
            padding-top: 6px;
        }

        .maint-filter-list label {
            font-weight: normal;
            font-size: 13px;
            padding: 2px 0;
            cursor: pointer;
        }

        .maint-filter-list input[type="checkbox"] {
            flex-shrink: 0;
            width: 14px;
            height: 14px;
        }

        .series-list {
            background: var(--bg-primary);
            border-radius: 6px;
            box-shadow: 0 1px 3px var(--shadow);
        }

        .series-list-header {
            padding: 12px 20px;
            display: grid;
            grid-template-columns: 120px 150px 1fr 70px 80px 120px 180px 200px;
            gap: 15px;
            align-items: center;
            background-color: var(--bg-secondary);
            border-bottom: 2px solid var(--border-color);
            font-weight: 600;
            font-size: 12px;
            text-transform: uppercase;
            color: var(--text-secondary);
            border-radius: 6px 6px 0 0;
        }

        .sortable-header {
            cursor: pointer;
            user-select: none;
            position: relative;
            padding-right: 16px;
        }

        .sortable-header:hover {
            color: var(--text-primary);
        }

        .sort-indicator {
            position: absolute;
            right: 0;
            font-size: 10px;
            opacity: 0.6;
        }

        .series-row {
            border-bottom: 1px solid var(--border-color);
            cursor: pointer;
            transition: background-color 0.2s;
        }

        .series-row:hover {
            background-color: var(--bg-hover);
        }

        .series-row.inactive {
            opacity: 0.6;
        }

        .series-row.hidden {
            display: none;
        }

        .series-header {
            padding: 12px 20px;
            display: grid;
            grid-template-columns: 120px 150px 1fr 70px 80px 120px 180px 200px;
            gap: 15px;
            align-items: center;
        }

        .series-idcol {
            display: flex;
            flex-direction: column;
            gap: 4px;
        }

        .series-links {
            display: flex;
            gap: 8px;
            font-size: 11px;
        }

        .series-id {
            font-weight: 600;
            color: var(--text-link);
            cursor: pointer;
            user-select: none;
            transition: opacity 0.2s;
        }

        .series-id:hover {
            opacity: 0.7;
        }

        .series-id:active {
            opacity: 0.5;
        }

        .series-author {
            display: flex;
            flex-direction: column;
            gap: 4px;
            color: var(--text-secondary);
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }

        .series-titlecol {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
            min-width: 0;
        }

        .series-title-badges {
            display: flex;
            flex-direction: column;
            align-items: flex-end;
            gap: 4px;
            flex-shrink: 0;
        }

        .series-title {
            /* Wrap onto a second line, then cut off with an ellipsis */
            display: -webkit-box;
            -webkit-box-orient: vertical;
            -webkit-line-clamp: 2;
            line-clamp: 2;
            overflow: hidden;
            overflow-wrap: anywhere;
        }

        .series-age {
            display: flex;
            flex-direction: column;
            gap: 2px;
            color: var(--text-secondary);
            font-size: 13px;
        }

        .series-score {
            color: var(--text-secondary);
            font-size: 13px;
            font-weight: 500;
        }

        .series-statecol {
            display: flex;
            flex-direction: column;
            gap: 4px;
        }

        .series-state {
            font-size: 11px;
        }

        .mute-clock {
            font-size: 14px;
            flex-shrink: 0;
            cursor: help;
        }

        .state-badge {
            padding: 3px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            white-space: nowrap;
        }

        .state-new {
            background-color: #ddf4ff;
            color: #0969da;
        }

        [data-theme="dark"] .state-new {
            background-color: #1a2d3d;
            color: #58a6ff;
        }

        .state-under-review {
            background-color: #fff5e6;
            color: #e67700;
        }

        [data-theme="dark"] .state-under-review {
            background-color: #3d2a1a;
            color: #ff9f40;
        }

        .state-needs-ack {
            background-color: #fff0e6;
            color: #cc5500;
        }

        [data-theme="dark"] .state-needs-ack {
            background-color: #3d1f0a;
            color: #ff8533;
        }

        .state-accepted {
            background-color: #dcffe4;
            color: #0e6027;
        }

        [data-theme="dark"] .state-accepted {
            background-color: #1a3d2a;
            color: #56d364;
        }

        .state-rejected {
            background-color: #ffeef0;
            color: #d73a49;
        }

        [data-theme="dark"] .state-rejected {
            background-color: #3d1319;
            color: #ff7b72;
        }

        .state-superseded,
        .state-deferred,
        .state-not-applicable,
        .state-archived {
            background-color: #f6f8fa;
            color: #586069;
        }

        [data-theme="dark"] .state-superseded,
        [data-theme="dark"] .state-deferred,
        [data-theme="dark"] .state-not-applicable,
        [data-theme="dark"] .state-archived {
            background-color: #30363d;
            color: #8b949e;
        }

        .series-checks {
            display: flex;
            gap: 5px;
            flex-wrap: wrap;
        }

        .check-badge {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 12px;
            font-weight: 500;
        }

        .check-success {
            background-color: #dcffe4;
            color: #0e6027;
        }

        [data-theme="dark"] .check-success {
            background-color: #1a3d2a;
            color: #56d364;
        }

        .check-fail {
            background-color: #ffeef0;
            color: #d73a49;
        }

        [data-theme="dark"] .check-fail {
            background-color: #3d1319;
            color: #ff7b72;
        }

        .check-warning {
            background-color: #fff5e6;
            color: #e67700;
        }

        [data-theme="dark"] .check-warning {
            background-color: #3d2a1a;
            color: #ff9f40;
        }

        .check-missing,
        .check-pending {
            background-color: #f1f8ff;
            color: #0366d6;
        }

        [data-theme="dark"] .check-missing,
        [data-theme="dark"] .check-pending {
            background-color: #1a2d3d;
            color: #58a6ff;
        }

        .check-passing {
            background-color: #dcffe4;
            color: #0e6027;
            border: 1px solid #34d058;
        }

        [data-theme="dark"] .check-passing {
            background-color: #1a3d2a;
            color: #56d364;
            border: 1px solid #238636;
        }

        .check-badge.clickable {
            cursor: pointer;
            text-decoration: none;
            display: inline-block;
        }

        .check-badge.clickable:hover {
            opacity: 0.8;
            text-decoration: underline;
        }

        .delegate-badge {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #e1e4e8;
            color: #24292e;
        }

        [data-theme="dark"] .delegate-badge {
            background-color: #30363d;
            color: #c9d1d9;
        }

        .unassigned-badge {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #ffeef0;
            color: #d73a49;
        }

        [data-theme="dark"] .unassigned-badge {
            background-color: #3d1319;
            color: #ff7b72;
        }

        .reviewer-badge {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #ddf4ff;
            color: #0969da;
        }

        [data-theme="dark"] .reviewer-badge {
            background-color: #1a2d3d;
            color: #58a6ff;
        }

        .reviewer-badge-original {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #f0f0f0;
            color: #606060;
            border: 1px solid #b0b0b0;
        }

        [data-theme="dark"] .reviewer-badge-original {
            background-color: #2a2a2a;
            color: #a0a0a0;
            border-color: #505050;
        }

        .reviewer-badge-comment {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 600;
            background-color: #dcffe4;
            color: #0e6027;
            border: 2px solid #34d058;
        }

        [data-theme="dark"] .reviewer-badge-comment {
            background-color: #1a3d2a;
            color: #56d364;
            border-color: #238636;
        }

        .reviewer-badge-internal {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #e8e8e8;
            color: #888888;
            border: 1px solid #c0c0c0;
        }

        [data-theme="dark"] .reviewer-badge-internal {
            background-color: #333333;
            color: #d0d0d0;
            border-color: #606060;
        }

        .reviewer-badge-full {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 600;
            background-color: #f0f0f0;
            color: #1b6635;
            border: 2px solid #34d058;
        }

        [data-theme="dark"] .reviewer-badge-full {
            background-color: #2a2a2a;
            color: #6bdb86;
            border-color: #3a7a4d;
        }

        .reviewer-badge-partial {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #f0f0f0;
            color: #606060;
            border: 1px solid #b0b0b0;
        }

        [data-theme="dark"] .reviewer-badge-partial {
            background-color: #2a2a2a;
            color: #a0a0a0;
            border-color: #505050;
        }

        .commenter-badge {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #fff9e6;
            color: #b58600;
            border: 1px solid #d4a800;
        }

        [data-theme="dark"] .commenter-badge {
            background-color: #3d3520;
            color: #f0c040;
            border-color: #8a7000;
        }

        .patch-count-badge {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #e1e4e8;
            color: #24292e;
            margin-right: 8px;
            min-width: 30px;
            display: inline-block;
            text-align: right;
        }

        [data-theme="dark"] .patch-count-badge {
            background-color: #30363d;
            color: #c9d1d9;
        }

        .tree-badge {
            padding: 2px 8px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 500;
            background-color: #e1e4e8;
            color: #24292e;
            margin-right: 8px;
        }

        [data-theme="dark"] .tree-badge {
            background-color: #30363d;
            color: #c9d1d9;
        }

        .company-badge {
            padding: 2px 6px;
            border-radius: 10px;
            font-size: 10px;
            font-weight: 500;
            background-color: #e8f4f8;
            color: #0969da;
            border: 1px solid #b8dae8;
            display: inline-block;
            max-width: 100%;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }

        [data-theme="dark"] .company-badge {
            background-color: #1a2d3d;
            color: #58a6ff;
            border-color: #2d4a5e;
        }

        .maintainer-icon,
        .reviewer-icon {
            font-size: 0.6em;
            display: inline-block;
            vertical-align: middle;
        }

        .series-row.expanded {
            border: 1px solid color-mix(in srgb, var(--text-link) 40%, transparent);
            border-radius: 4px;
            margin: 4px 0;
        }

        .series-row.expanded .series-header {
            border-bottom: 1px solid var(--border-color);
        }

        .patches-container {
            display: none;
            background-color: var(--bg-hover);
        }

        .series-row.expanded .patches-container {
            display: block;
        }

        .patch-row {
            padding: 10px 20px 10px 60px;
            border-bottom: 1px solid var(--border-color);
            display: grid;
            grid-template-columns: 1fr 100px 180px 200px 150px;
            gap: 15px;
            align-items: start;
        }

        .patch-row:last-child {
            border-bottom: none;
        }

        .patch-info {
            display: flex;
            flex-direction: column;
            gap: 6px;
        }

        .patch-name {
            font-size: 13px;
            font-weight: 500;
        }

        .patch-author {
            font-size: 12px;
            color: var(--text-secondary);
        }

        .failed-check-item {
            font-size: 12px;
            padding: 4px 8px;
            margin: 2px 0;
            background: #ffeef0;
            border-left: 3px solid #d73a49;
            border-radius: 3px;
            color: #d73a49;
        }

        .failed-check-item.warning {
            background: #fff5e6;
            border-left-color: #e67700;
            color: #e67700;
        }

        [data-theme="dark"] .failed-check-item {
            background: #3d1319;
            color: #ff7b72;
            border-left-color: #ff7b72;
        }

        [data-theme="dark"] .failed-check-item.warning {
            background: #3d2a1a;
            color: #ff9f40;
            border-left-color: #ff9f40;
        }

        .failed-check-item.clickable {
            cursor: pointer;
        }

        .failed-check-item.clickable:hover {
            opacity: 0.8;
            background: #ffd7dc;
        }

        [data-theme="dark"] .failed-check-item.clickable:hover {
            background: #4d1a21;
        }

        .failed-check-context {
            font-weight: 600;
        }

        .failed-check-description {
            color: var(--text-secondary);
            margin-left: 8px;
        }

        .patch-score {
            color: var(--text-secondary);
            font-size: 12px;
        }

        .score-comments {
            font-size: 11px;
            color: var(--text-secondary);
            margin-top: 4px;
        }

        .stats {
            padding: 6px 10px;
            background: var(--bg-hover);
            border-radius: 6px;
            font-size: 13px;
            color: var(--text-secondary);
            white-space: nowrap;
        }

        /* The table needs roughly 900px. Below that every series becomes
         * a card: ID, age and score on top, then one line per column. */
        @media (max-width: 900px) {
            body {
                padding: 8px;
            }

            header {
                position: relative;
                padding: 12px;
                margin-bottom: 8px;
            }

            h1 {
                font-size: 18px;
            }

            .stats {
                white-space: normal;
            }

            .controls {
                gap: 8px 12px;
                margin-top: 10px;
            }

            /* iOS zooms into anything below 16px on focus */
            select, input[type="search"] {
                font-size: 16px;
            }

            button {
                padding: 8px 12px;
            }

            .maint-filter {
                position: static;
            }

            .maint-filter-panel {
                left: 8px;
                right: 8px;
                width: auto;
                max-width: none;
            }

            .maint-filter-list {
                max-height: 50vh;
            }

            .maint-filter-list label {
                padding: 6px 0;
            }

            /* Only the sortable columns are left, as sort buttons */
            .series-list-header {
                display: flex;
                flex-wrap: wrap;
                gap: 6px 16px;
                padding: 10px 12px;
            }

            .series-list-header > :not(.sortable-header) {
                display: none;
            }

            .series-list-header::before {
                content: "Sort:";
            }

            .series-header {
                display: flex;
                flex-wrap: wrap;
                align-items: baseline;
                gap: 6px 12px;
                padding: 10px 12px;
            }

            .series-header > :empty {
                display: none;
            }

            .series-idcol {
                flex: 1;
                flex-direction: row;
                align-items: baseline;
                gap: 12px;
            }

            .series-links {
                font-size: 13px;
                gap: 12px;
            }

            .series-age {
                flex-direction: row;
                gap: 4px;
            }

            .series-titlecol,
            .series-author,
            .series-statecol,
            .series-reviewers,
            .series-check-summary {
                flex-basis: 100%;
            }

            .series-titlecol {
                order: 1;
                align-items: flex-start;
            }

            /* No hover tooltip on touch, so expanding shows the full title */
            .series-row.expanded .series-title {
                -webkit-line-clamp: unset;
                line-clamp: unset;
            }

            .series-author {
                order: 2;
                flex-direction: row;
                align-items: center;
                gap: 8px;
            }

            .series-author > div {
                min-width: 0;
            }

            .series-author .company-badge {
                flex-shrink: 0;
                max-width: 50%;
            }

            .series-statecol {
                order: 3;
                flex-direction: row;
                flex-wrap: wrap;
                align-items: center;
                gap: 5px;
            }

            .series-reviewers {
                order: 4;
            }

            .series-check-summary {
                order: 5;
            }

            .patch-row {
                display: flex;
                flex-direction: column;
                gap: 6px;
                padding: 10px 12px 10px 24px;
            }

            .patch-row > :empty {
                display: none;
            }
        }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <div class="header-top">
                <h1><img src="suie.png" alt="Suie">Suie - Patch Review Queue</h1>
                <div class="header-right">
                    <div class="stats">
                        Generated: <span id="generated-time"></span> ago |
                        Series: <span id="visible-series"></span> / <span id="total-series"></span> |
                        Patches: <span id="visible-patches"></span> / <span id="total-patches"></span>
                    </div>
                    <button id="theme-toggle" title="Toggle dark mode">🌓</button>
                </div>
            </div>
            <div class="controls">
                <div class="control-group">
                    <input type="checkbox" id="show-inactive" {% if not hide_inactive_default %}checked{% endif %}>
                    <label for="show-inactive">Inactive</label>
                </div>
                <div class="control-group">
                    <label for="needs-ack-filter">Needs ACK:</label>
                    <select id="needs-ack-filter">
                        <option value="hide">Hide</option>
                        <option value="any" selected>Any</option>
                        <option value="only">Only</option>
                    </select>
                </div>
                <div class="control-group">
                    <label for="min-age-filter">Min age:</label>
                    <select id="min-age-filter">
                        <option value="0">All</option>
                        <option value="3">3h+</option>
                        <option value="6">6h+</option>
                        <option value="9">9h+</option>
                        <option value="12">12h+</option>
                        <option value="15">15h+</option>
                        <option value="18">18h+</option>
                        <option value="21">21h+</option>
                        <option value="24">1d+</option>
                        <option value="36">1.5d+</option>
                        <option value="48">2d+</option>
                        <option value="72">3d+</option>
                    </select>
                </div>
                <div class="control-group">
                    <label for="idle-filter">Idle time:</label>
                    <select id="idle-filter">
                        <option value="0">All</option>
                        <option value="3">3h+</option>
                        <option value="6">6h+</option>
                        <option value="9">9h+</option>
                        <option value="12">12h+</option>
                        <option value="15">15h+</option>
                        <option value="18">18h+</option>
                        <option value="21">21h+</option>
                        <option value="24">1d+</option>
                        <option value="36">1.5d+</option>
                        <option value="48">2d+</option>
                        <option value="72">3d+</option>
                    </select>
                </div>
                <div class="control-group">
                    <label for="delegate-filter">Delegate:</label>
                    <select id="delegate-filter">
                        <option value="">All</option>
                        <option value="__none__">Unassigned</option>
                        {% for delegate in delegates %}
                        <option value="{{ delegate }}">{{ delegate }}</option>
                        {% endfor %}
                    </select>
                </div>
                <div class="control-group">
                    <input type="checkbox" id="include-unassigned">
                    <label for="include-unassigned">Unassigned</label>
                </div>
                <div class="control-group">
                    <label for="tree-filter">Tree:</label>
                    <select id="tree-filter">
                        <option value="">All</option>
                        <option value="__none__">No tree</option>
                        {% for tree in tree_designations %}
                        <option value="{{ tree }}">{{ tree }}</option>
                        {% endfor %}
                    </select>
                </div>
                {% if maintainers_filter %}
                <div class="control-group maint-filter">
                    <button id="maint-filter-toggle" aria-label="MAINTAINERS filter">
                        Ⓜ
                        <svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
                            <path d="M1 2h14l-5.5 6.5V14l-3-1.5V8.5z"/>
                        </svg>
                    </button>
                    <div class="maint-filter-panel" id="maint-filter-panel" hidden>
                        <label>
                            <input type="checkbox" id="maint-filter-enabled">
                            Filter by MAINTAINERS entry
                        </label>
                        <input type="search" id="maint-filter-search" placeholder="Search entries">
                        <div class="maint-filter-list" id="maint-filter-list"></div>
                    </div>
                </div>
                {% endif %}
                <div class="control-group fold-all">
                    <button id="fold-all" title="Collapse all expanded series">Fold All</button>
                </div>
                <button id="filters-unfold" aria-expanded="false" hidden></button>
            </div>
        </header>

        <div class="series-list" id="series-list">
            <!-- Series will be inserted here by JavaScript -->
        </div>
    </div>

    <script>
{{ tip_js | safe }}

        // Data embedded from Python
        // All dates are in ISO 8601 format with UTC timezone (from Patchwork API)
        const seriesData = {{ series_list | tojson }};
        const generatedAt = "{{ generated_at }}";
        const sashikoUrl = {{ sashiko_url | tojson }};
        const maintainersFilter = {{ maintainers_filter | tojson }};

        // Sorting state
        let currentSort = {
            column: 'score',  // Default sort by score
            direction: 'asc'  // ascending (lower score = higher priority)
        };

        // Initialize UI
        document.addEventListener('DOMContentLoaded', () => {
            initializeTheme();
            initializeUI();
            loadMutedSeries();
            loadFiltersFromURL();
            loadIncludeUnassigned();
            initMaintainersFilter();
            initFilterFolding();
            renderSeries();
            updateStats();

            // Event listeners
            document.getElementById('show-inactive').addEventListener('change', renderSeries);
            document.getElementById('needs-ack-filter').addEventListener('change', renderSeries);
            document.getElementById('min-age-filter').addEventListener('change', renderSeries);
            document.getElementById('idle-filter').addEventListener('change', renderSeries);
            document.getElementById('delegate-filter').addEventListener('change', onDelegateChange);
            document.getElementById('include-unassigned').addEventListener('change', onIncludeUnassignedChange);
            document.getElementById('tree-filter').addEventListener('change', onTreeChange);
            document.getElementById('fold-all').addEventListener('click', foldAllSeries);
            document.getElementById('theme-toggle').addEventListener('click', toggleTheme);
        });

        function initializeTheme() {
            // Load theme preference from localStorage or use system preference
            const savedTheme = localStorage.getItem('theme');
            const systemPrefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;

            if (savedTheme) {
                document.documentElement.setAttribute('data-theme', savedTheme);
            } else if (systemPrefersDark) {
                document.documentElement.setAttribute('data-theme', 'dark');
            }
        }

        function toggleTheme() {
            const currentTheme = document.documentElement.getAttribute('data-theme');
            const newTheme = currentTheme === 'dark' ? 'light' : 'dark';

            document.documentElement.setAttribute('data-theme', newTheme);
            localStorage.setItem('theme', newTheme);
        }

        function initializeUI() {
            // Display generated time with relative time
            const genTime = new Date(generatedAt);
            document.getElementById('generated-time').textContent = formatRelativeTime(genTime);
            document.getElementById('total-series').textContent = seriesData.length;

            // Count total patches
            const totalPatches = seriesData.reduce((sum, series) => sum + series.patches.length, 0);
            document.getElementById('total-patches').textContent = totalPatches;
        }

        function loadFiltersFromURL() {
            // Read URL parameters
            const urlParams = new URLSearchParams(window.location.search);
            const delegate = urlParams.get('delegate');
            const tree = urlParams.get('tree');

            // Set delegate filter if present in URL
            if (delegate) {
                const delegateSelect = document.getElementById('delegate-filter');
                // Check if this delegate exists in the options
                const option = Array.from(delegateSelect.options).find(opt => opt.value === delegate);
                if (option) {
                    delegateSelect.value = delegate;
                }
            }

            // Set tree filter if present in URL
            if (tree) {
                const treeSelect = document.getElementById('tree-filter');
                // Check if this tree exists in the options
                const option = Array.from(treeSelect.options).find(opt => opt.value === tree);
                if (option) {
                    treeSelect.value = tree;
                }
            }
        }

        function updateURL() {
            // Update URL with current filter state
            const delegateFilter = document.getElementById('delegate-filter').value;
            const treeFilter = document.getElementById('tree-filter').value;
            const url = new URL(window.location);

            if (delegateFilter) {
                url.searchParams.set('delegate', delegateFilter);
            } else {
                url.searchParams.delete('delegate');
            }

            if (treeFilter) {
                url.searchParams.set('tree', treeFilter);
            } else {
                url.searchParams.delete('tree');
            }

            // Update URL without page reload
            window.history.pushState({}, '', url);
        }

        function onDelegateChange() {
            updateURL();
            renderSeries();
        }

        function onTreeChange() {
            updateURL();
            renderSeries();
        }

        // Wanting to see the unassigned series is a mode people stay in
        // rather than a per visit choice, so keep it across reloads
        const UNASSIGNED_STORAGE_KEY = 'suie.unassigned';

        function loadIncludeUnassigned() {
            try {
                document.getElementById('include-unassigned').checked =
                    localStorage.getItem(UNASSIGNED_STORAGE_KEY) === 'true';
            } catch (err) {
                console.error('Failed to load the unassigned filter:', err);
            }
        }

        function onIncludeUnassignedChange() {
            const checked = document.getElementById('include-unassigned').checked;

            try {
                localStorage.setItem(UNASSIGNED_STORAGE_KEY, String(checked));
            } catch (err) {
                console.error('Failed to save the unassigned filter:', err);
            }
            renderSeries();
        }

        function isUnassigned(series) {
            return !series.delegates || series.delegates.length === 0;
        }

        // Series can be narrowed down to the MAINTAINERS entries their
        // patches hit. Picking the entries is tedious, so the filter as
        // a whole can be switched off and back on without losing them:
        // from the panel, or with a middle click on the funnel.
        const MAINT_SELECTED_STORAGE_KEY = 'suie.maintainers';
        const MAINT_ENABLED_STORAGE_KEY = 'suie.maintainers.enabled';

        let maintSelected = new Set();
        let maintEnabled = false;

        function loadMaintainersFilter() {
            try {
                maintSelected = new Set(JSON.parse(localStorage.getItem(MAINT_SELECTED_STORAGE_KEY)) || []);
                maintEnabled = localStorage.getItem(MAINT_ENABLED_STORAGE_KEY) === 'true';
            } catch (err) {
                console.error('Failed to load the MAINTAINERS filter:', err);
            }
        }

        function saveMaintainersFilter() {
            try {
                localStorage.setItem(MAINT_SELECTED_STORAGE_KEY, JSON.stringify([...maintSelected]));
                localStorage.setItem(MAINT_ENABLED_STORAGE_KEY, String(maintEnabled));
            } catch (err) {
                console.error('Failed to save the MAINTAINERS filter:', err);
            }
        }

        function updateMaintainersToggle() {
            const button = document.getElementById('maint-filter-toggle');

            button.classList.toggle('active', maintEnabled);
            button.title = `MAINTAINERS filter: ${maintEnabled ? 'on' : 'off'}, ` +
                `${maintSelected.size} selected\nMiddle click to turn on or off`;
            document.getElementById('maint-filter-enabled').checked = maintEnabled;
        }

        function setMaintainersFilterEnabled(enabled) {
            maintEnabled = enabled;
            saveMaintainersFilter();
            updateMaintainersToggle();
            renderSeries();
        }

        function initMaintainersFilter() {
            if (!maintainersFilter.length) {
                return;
            }

            loadMaintainersFilter();

            const button = document.getElementById('maint-filter-toggle');
            const panel = document.getElementById('maint-filter-panel');
            const list = document.getElementById('maint-filter-list');
            const search = document.getElementById('maint-filter-search');

            maintainersFilter.forEach(title => {
                const label = document.createElement('label');
                const checkbox = document.createElement('input');
                checkbox.type = 'checkbox';
                checkbox.checked = maintSelected.has(title);
                checkbox.addEventListener('change', () => {
                    if (checkbox.checked) {
                        maintSelected.add(title);
                    } else {
                        maintSelected.delete(title);
                    }
                    saveMaintainersFilter();
                    updateMaintainersToggle();
                    if (maintEnabled) {
                        renderSeries();
                    }
                });
                label.appendChild(checkbox);
                label.appendChild(document.createTextNode(title));
                list.appendChild(label);
            });

            search.addEventListener('input', () => {
                const query = search.value.toLowerCase();
                list.querySelectorAll('label').forEach(label => {
                    label.hidden = !label.textContent.toLowerCase().includes(query);
                });
            });

            document.getElementById('maint-filter-enabled').addEventListener('change', (e) => {
                setMaintainersFilterEnabled(e.target.checked);
            });

            button.addEventListener('click', () => {
                panel.hidden = !panel.hidden;
                if (!panel.hidden) {
                    search.focus();
                }
            });

            // Middle click would start an autoscroll otherwise
            button.addEventListener('mousedown', (e) => {
                if (e.button === 1) {
                    e.preventDefault();
                }
            });

            button.addEventListener('auxclick', (e) => {
                if (e.button !== 1) {
                    return;
                }
                e.preventDefault();
                setMaintainersFilterEnabled(!maintEnabled);
            });

            document.addEventListener('click', (e) => {
                if (!panel.hidden && !e.target.closest('.maint-filter')) {
                    panel.hidden = true;
                }
            });

            document.addEventListener('keydown', (e) => {
                if (e.key === 'Escape') {
                    panel.hidden = true;
                }
            });

            updateMaintainersToggle();
        }

        // Only as many filters as fit on one line are shown, the rest are
        // folded away behind a button. Filters left at their default go
        // first, starting from the last one, set ones are what explains the
        // queue. A set filter which still had to be folded away lights the
        // button up, the queue is missing series and nothing else on the
        // screen would say why. Fold All is folded away first while there is
        // nothing to fold, and goes first and stays otherwise.
        const FILTERS_UNFOLDED_STORAGE_KEY = 'suie.filters-unfolded';
        let filtersUnfolded = false;
        let seriesExpanded = false;

        function filterName(group) {
            const label = group.querySelector(':scope > label');
            if (label) {
                return label.textContent.replace(/:$/, '');
            }
            const button = group.querySelector('button');
            return button.getAttribute('aria-label') || button.textContent;
        }

        function isFilterSet(group) {
            if (group.querySelector(':scope > button.active')) {
                return true;
            }
            return [...group.querySelectorAll(':scope > select, :scope > input')].some(el => {
                if (el.type === 'checkbox') {
                    return el.checked !== el.defaultChecked;
                }
                const initial = [...el.options].findIndex(opt => opt.defaultSelected);
                return el.selectedIndex !== Math.max(initial, 0);
            });
        }

        function layoutFilters() {
            const bar = document.querySelector('.controls');
            const button = document.getElementById('filters-unfold');
            const foldAll = bar.querySelector('.fold-all');
            const groups = [...bar.querySelectorAll(':scope > .control-group')];

            groups.forEach(group => group.classList.remove('folded'));
            foldAll.classList.remove('first');
            button.hidden = true;

            // Groups differ in height, anything starting below the bottom
            // of the first one is on the next line
            const lineEnd = groups[0].getBoundingClientRect().bottom;
            const wrapped = el => el.getBoundingClientRect().top >= lineEnd;
            if (!groups.some(wrapped)) {
                return;
            }

            button.hidden = false;
            button.setAttribute('aria-expanded', String(filtersUnfolded));
            button.textContent = filtersUnfolded ? 'Hide filters ▴' : 'More filters ▾';
            button.classList.remove('active');
            button.title = '';
            if (filtersUnfolded) {
                return;
            }

            let foldable = groups;
            if (seriesExpanded) {
                foldAll.classList.add('first');
                foldable = groups.filter(group => group !== foldAll);
            }

            const set = foldable.filter(isFilterSet);
            const unset = foldable.filter(group => !set.includes(group));
            for (const group of [...unset.reverse(), ...set.reverse()]) {
                if (!wrapped(button)) {
                    break;
                }
                group.classList.add('folded');
            }

            const folded = groups.filter(group => group.classList.contains('folded'));
            const foldedSet = folded.filter(group => set.includes(group));
            button.classList.toggle('active', foldedSet.length > 0);
            button.title = folded.map(filterName).join(', ');
            if (foldedSet.length) {
                button.title += `\nSet: ${foldedSet.map(filterName).join(', ')}`;
            }
        }

        function initFilterFolding() {
            try {
                filtersUnfolded = localStorage.getItem(FILTERS_UNFOLDED_STORAGE_KEY) === 'true';
            } catch (err) {
                console.error('Failed to load the filter folding:', err);
            }

            document.getElementById('filters-unfold').addEventListener('click', () => {
                filtersUnfolded = !filtersUnfolded;
                try {
                    localStorage.setItem(FILTERS_UNFOLDED_STORAGE_KEY, String(filtersUnfolded));
                } catch (err) {
                    console.error('Failed to save the filter folding:', err);
                }
                layoutFilters();
            });
            window.addEventListener('resize', layoutFilters);
            layoutFilters();
        }

        function matchesMaintainersFilter(series) {
            return series.patches.some(patch =>
                (patch.maintainers || []).some(title => maintSelected.has(title))
            );
        }

        // Series muted by the user with a middle click, mapping the series ID
        // to the time the mute was set. Muting is purely visual, it marks
        // series we already acted on but which the backend has not caught up
        // with yet. Mutes survive reloads but expire after an hour.
        const MUTE_STORAGE_KEY = 'suie.muted';
        const MUTE_LIFETIME_MS = 60 * 60 * 1000;

        let mutedSeries = {};

        function loadMutedSeries() {
            try {
                mutedSeries = JSON.parse(localStorage.getItem(MUTE_STORAGE_KEY)) || {};
            } catch (err) {
                console.error('Failed to load muted series:', err);
                mutedSeries = {};
            }
            pruneMutedSeries();
        }

        function saveMutedSeries() {
            try {
                localStorage.setItem(MUTE_STORAGE_KEY, JSON.stringify(mutedSeries));
            } catch (err) {
                console.error('Failed to save muted series:', err);
            }
        }

        function pruneMutedSeries() {
            // Drop mutes older than an hour, and anything we can't make
            // sense of, so bad state can't stick around forever
            const cutoff = Date.now() - MUTE_LIFETIME_MS;
            let changed = false;

            Object.entries(mutedSeries).forEach(([id, muted]) => {
                if (!(muted > cutoff)) {
                    delete mutedSeries[id];
                    changed = true;
                }
            });

            if (changed) {
                saveMutedSeries();
            }
        }

        function isMuted(series) {
            return mutedSeries[series.id] !== undefined;
        }

        function toggleMute(series, row) {
            if (isMuted(series)) {
                delete mutedSeries[series.id];
            } else {
                mutedSeries[series.id] = Date.now();
            }
            saveMutedSeries();
            applyMuteState(series, row);
        }

        function applyMuteState(series, row) {
            // Muted series get the same dimming as inactive ones, they are
            // not filtered out, the clock says why the row is dimmed
            const muted = isMuted(series);

            row.classList.toggle('inactive', muted || series.is_inactive);
            row.querySelector('.mute-clock').hidden = !muted;
            renderSeriesChecks(series, row.querySelector('.series-check-summary'),
                               muted);
        }

        // Check badges for the series header. Muted series get one badge per
        // state with a count instead of one per check, they are commonly the
        // ones with a wall of missing and failed checks and their names are
        // not worth the vertical space once we decided to ignore them.
        function renderSeriesChecks(series, checksEl, collapsed) {
            const summary = series.checks_summary;
            const groups = [
                {checks: summary.failed || [], cls: 'check-fail',
                 word: 'failed', symbol: '✗'},
                {checks: summary.warning || [], cls: 'check-warning',
                 word: 'warning', symbol: '⚠'},
                {checks: summary.missing || [], cls: 'check-missing',
                 word: 'missing', symbol: '?'},
                {checks: summary.pending || [], cls: 'check-pending',
                 word: 'pending', symbol: '⋯'}
            ];

            checksEl.innerHTML = '';

            groups.forEach(group => {
                if (collapsed) {
                    if (group.checks.length === 0) {
                        return;
                    }
                    const badge = document.createElement('span');
                    badge.className = `check-badge ${group.cls}`;
                    badge.textContent = `${group.symbol} ${group.checks.length}`;
                    badge.title = `Check ${group.word}: ${group.checks.join(', ')}`;
                    checksEl.appendChild(badge);
                    return;
                }

                group.checks.forEach(check => {
                    const badge = document.createElement('span');
                    badge.className = `check-badge ${group.cls}`;
                    badge.textContent = check;
                    badge.title = `Check ${group.word}: ${check}`;
                    checksEl.appendChild(badge);
                });
            });

            if (summary.passing > 0) {
                const passingBadge = document.createElement('span');
                passingBadge.className = 'check-badge check-passing';
                passingBadge.textContent = `✓ ${summary.passing}`;
                passingBadge.title = `${summary.passing} checks passing`;
                checksEl.appendChild(passingBadge);
            }
        }

        function renderSeries() {
            const container = document.getElementById('series-list');
            const showInactive = document.getElementById('show-inactive').checked;
            const needsAckFilter = document.getElementById('needs-ack-filter').value;
            const minAgeFilter = parseInt(document.getElementById('min-age-filter').value);
            const idleFilter = parseInt(document.getElementById('idle-filter').value);
            const delegateFilter = document.getElementById('delegate-filter').value;
            const includeUnassigned = document.getElementById('include-unassigned').checked;
            const treeFilter = document.getElementById('tree-filter').value;

            pruneMutedSeries();

            container.innerHTML = '';

            // Add header row with sortable columns
            const headerRow = document.createElement('div');
            headerRow.className = 'series-list-header';

            const headers = [
                {text: 'ID', sortable: true, key: 'id'},
                {text: 'Author', sortable: false},
                {text: 'Title', sortable: false},
                {text: 'Age', sortable: true, key: 'age'},
                {text: 'Score', sortable: true, key: 'score'},
                {text: 'State', sortable: false},
                {text: 'Reviews', sortable: true, key: 'reviews'},
                {text: 'Checks', sortable: true, key: 'checks'}
            ];

            headers.forEach(header => {
                const headerCell = document.createElement('div');
                if (header.sortable) {
                    headerCell.className = 'sortable-header';
                    headerCell.textContent = header.text;

                    // Add sort indicator if this column is currently sorted
                    if (currentSort.column === header.key) {
                        const indicator = document.createElement('span');
                        indicator.className = 'sort-indicator';
                        indicator.textContent = currentSort.direction === 'asc' ? '▲' : '▼';
                        headerCell.appendChild(indicator);
                    }

                    headerCell.addEventListener('click', () => {
                        handleSort(header.key);
                    });
                } else {
                    headerCell.textContent = header.text;
                }
                headerRow.appendChild(headerCell);
            });

            container.appendChild(headerRow);

            // Filter and sort data
            let filteredSeries = seriesData.filter(series => {
                // Apply inactive filter
                if (!showInactive && series.is_inactive) {
                    return false;
                }

                // Apply needs-ack filter
                if (needsAckFilter === 'hide' && series.needs_ack) {
                    return false;
                }
                if (needsAckFilter === 'only' && !series.needs_ack) {
                    return false;
                }

                // Apply minimum age filter (based on weekday hours)
                if (minAgeFilter > 0 && series.age_weekday_hours < minAgeFilter) {
                    return false;
                }

                // Apply idle time filter (wall clock, weekends count)
                if (idleFilter > 0 && series.idle_hours < idleFilter) {
                    return false;
                }

                // Apply delegate filter, unassigned series are let through
                // regardless when they are explicitly asked for
                if (delegateFilter && !(includeUnassigned && isUnassigned(series))) {
                    if (delegateFilter === '__none__') {
                        if (!isUnassigned(series)) {
                            return false;
                        }
                    } else {
                        const hasDelegateMatch = series.patches.some(patch =>
                            patch.delegate === delegateFilter
                        );
                        if (!hasDelegateMatch) {
                            return false;
                        }
                    }
                }

                // Apply MAINTAINERS filter, only while it's offered, so a
                // stale setting can't hide everything
                if (maintEnabled && maintainersFilter.length &&
                    !matchesMaintainersFilter(series)) {
                    return false;
                }

                // Apply tree designation filter
                if (treeFilter) {
                    if (treeFilter === '__none__') {
                        // Show only series with no tree designation
                        if (series.tree_designation) {
                            return false;
                        }
                    } else {
                        // Show only series with matching tree designation
                        if (series.tree_designation !== treeFilter) {
                            return false;
                        }
                    }
                }

                return true;
            });

            // Apply sorting if not default
            if (currentSort.column !== null) {
                filteredSeries = sortSeries(filteredSeries, currentSort.column, currentSort.direction);
            }

            // Unassigned series need a human to pick them up, they go
            // above whatever the scoring came up with
            if (includeUnassigned) {
                filteredSeries = [...filteredSeries.filter(isUnassigned),
                                  ...filteredSeries.filter(series => !isUnassigned(series))];
            }

            let visibleCount = filteredSeries.length;
            let visiblePatchCount = filteredSeries.reduce((sum, s) => sum + s.patches.length, 0);

            filteredSeries.forEach(series => {
                container.appendChild(createSeriesRow(series));
            });
            updateFoldAll();

            document.getElementById('visible-series').textContent = visibleCount;
            document.getElementById('visible-patches').textContent = visiblePatchCount;
        }

        function handleSort(column) {
            // Cycle through: default direction -> opposite direction -> reset to score
            if (currentSort.column === column) {
                // Already sorting by this column
                const defaultDirection = (column === 'score' || column === 'checks') ? 'asc' : 'desc';

                if (currentSort.direction === defaultDirection) {
                    // Second click: toggle to opposite of default direction
                    currentSort.direction = defaultDirection === 'asc' ? 'desc' : 'asc';
                } else {
                    // Third click: currently at opposite of default, reset to score
                    currentSort.column = 'score';
                    currentSort.direction = 'asc';
                }
            } else {
                // First click on this column - set default direction
                currentSort.column = column;
                if (column === 'score' || column === 'checks') {
                    currentSort.direction = 'asc';  // Lower is better
                } else {
                    currentSort.direction = 'desc';  // Higher/newer is better
                }
            }

            renderSeries();
        }

        function calculateReviewScore(series) {
            // Full review (comment) = +5, full review (original) = +3, partial review = +1, open comments = -1
            let score = 0;
            score += (series.reviewers_full_comment || []).length * 5;
            score += (series.reviewers_full_original || []).length * 3;
            score += (series.reviewers_partial || []).length * 1;
            score -= (series.commenters || []).length * 1;
            return score;
        }

        function calculateCheckScore(series) {
            // Fails = +5, warnings = +1, missing checks = +10, pending = 0
            let score = 0;
            score += (series.checks_summary.failed || []).length * 5;
            score += (series.checks_summary.warning || []).length * 1;
            score += (series.checks_summary.missing || []).length * 10;
            return score;
        }

        function sortSeries(series, column, direction) {
            const sorted = [...series];

            sorted.sort((a, b) => {
                let aVal, bVal;

                switch (column) {
                    case 'id':
                        aVal = a.id;
                        bVal = b.id;
                        break;
                    case 'age':
                        aVal = a.age_total_hours;
                        bVal = b.age_total_hours;
                        break;
                    case 'score':
                        aVal = a.score;
                        bVal = b.score;
                        break;
                    case 'reviews':
                        aVal = calculateReviewScore(a);
                        bVal = calculateReviewScore(b);
                        break;
                    case 'checks':
                        aVal = calculateCheckScore(a);
                        bVal = calculateCheckScore(b);
                        break;
                    default:
                        return 0;
                }

                // Handle numeric comparison
                if (direction === 'asc') {
                    return aVal - bVal;
                } else {
                    return bVal - aVal;
                }
            });

            return sorted;
        }

        function createSeriesRow(series) {
            const row = document.createElement('div');
            row.className = 'series-row' + (series.is_inactive ? ' inactive' : '');

            const header = document.createElement('div');
            header.className = 'series-header';

            // Series ID + Links (column with ID on top, links below)
            const idLinksEl = document.createElement('div');
            idLinksEl.className = 'series-idcol';

            const idEl = document.createElement('div');
            idEl.className = 'series-id';
            idEl.textContent = `#${series.id}`;
            idEl.title = 'Click to copy ID to clipboard';

            // Add click handler to copy ID to clipboard
            idEl.addEventListener('click', (e) => {
                e.stopPropagation();  // Don't trigger row expansion

                // Copy just the number to clipboard
                navigator.clipboard.writeText(series.id.toString()).then(() => {
                    // Visual feedback: briefly change the text
                    const originalText = idEl.textContent;
                    idEl.textContent = '✓ Copied';

                    setTimeout(() => {
                        idEl.textContent = originalText;
                    }, 1000);
                }).catch(err => {
                    console.error('Failed to copy to clipboard:', err);
                    // Fallback: show error briefly
                    const originalText = idEl.textContent;
                    idEl.textContent = '✗ Failed';

                    setTimeout(() => {
                        idEl.textContent = originalText;
                    }, 1000);
                });
            });

            idLinksEl.appendChild(idEl);

            // Links container
            const linksEl = document.createElement('div');
            linksEl.className = 'series-links';

            if (series.lore_url) {
                const loreLink = document.createElement('a');
                loreLink.href = series.lore_url;
                loreLink.textContent = 'Lore';
                loreLink.target = '_blank';
                loreLink.style.color = 'var(--text-link)';
                loreLink.style.textDecoration = 'none';
                loreLink.style.fontWeight = '500';
                loreLink.addEventListener('click', (e) => e.stopPropagation());
                loreLink.addEventListener('mouseover', () => loreLink.style.textDecoration = 'underline');
                loreLink.addEventListener('mouseout', () => loreLink.style.textDecoration = 'none');
                linksEl.appendChild(loreLink);
            }

            if (series.patchwork_url) {
                const pwLink = document.createElement('a');
                pwLink.href = series.patchwork_url;
                pwLink.textContent = 'PW';
                pwLink.target = '_blank';
                pwLink.style.color = 'var(--text-link)';
                pwLink.style.textDecoration = 'none';
                pwLink.style.fontWeight = '500';
                pwLink.addEventListener('click', (e) => e.stopPropagation());
                pwLink.addEventListener('mouseover', () => pwLink.style.textDecoration = 'underline');
                pwLink.addEventListener('mouseout', () => pwLink.style.textDecoration = 'none');
                linksEl.appendChild(pwLink);
            }

            if (series.lore_url && sashikoUrl) {
                const msgid = series.lore_url.replace(/.*\/r\//, '').replace(/\/$/, '');
                const shLink = document.createElement('a');
                shLink.href = `${sashikoUrl}${msgid}`;
                shLink.textContent = 'Sh';
                shLink.target = '_blank';
                shLink.style.color = 'var(--text-link)';
                shLink.style.textDecoration = 'none';
                shLink.style.fontWeight = '500';
                shLink.addEventListener('click', (e) => e.stopPropagation());
                shLink.addEventListener('mouseover', () => shLink.style.textDecoration = 'underline');
                shLink.addEventListener('mouseout', () => shLink.style.textDecoration = 'none');
                linksEl.appendChild(shLink);
            }

            idLinksEl.appendChild(linksEl);
            header.appendChild(idLinksEl);

            // Author (with company badge below)
            const authorEl = document.createElement('div');
            authorEl.className = 'series-author';

            const authorNameEl = document.createElement('div');
            // Wrap Ⓜ and Ⓡ symbols in styled spans
            let authorHtml = escapeHtml(series.author);
            authorHtml = authorHtml.replace(/ Ⓜ/g, ' <span class="maintainer-icon">Ⓜ</span>');
            authorHtml = authorHtml.replace(/ Ⓡ/g, ' <span class="reviewer-icon">Ⓡ</span>');
            authorNameEl.innerHTML = authorHtml;

            // Check if author is a maintainer (Ⓜ) or reviewer (Ⓡ)
            const authorIsMaintainer = series.author.includes(' Ⓜ');
            const authorIsReviewer = series.author.includes(' Ⓡ');
            if (authorIsMaintainer) {
                authorNameEl.title = `${series.author} (Maintainer of modified paths)`;
            } else if (authorIsReviewer) {
                authorNameEl.title = `${series.author} (Reviewer of modified paths)`;
            } else {
                authorNameEl.title = series.author;
            }
            authorNameEl.classList.add('tip');
            authorNameEl.style.overflow = 'hidden';
            authorNameEl.style.textOverflow = 'ellipsis';
            authorNameEl.style.whiteSpace = 'nowrap';
            authorEl.appendChild(authorNameEl);

            if (series.author_company) {
                const companyBadge = document.createElement('span');
                companyBadge.className = 'company-badge tip';
                companyBadge.textContent = series.author_company;
                companyBadge.title = `Company: ${series.author_company}`;
                authorEl.appendChild(companyBadge);
            }

            header.appendChild(authorEl);

            // Title container with title left-aligned and badges right-aligned
            const titleContainerEl = document.createElement('div');
            titleContainerEl.className = 'series-titlecol';

            // Get tree designation from backend (may have been extracted from first patch)
            const treeDesignation = series.tree_designation || null;

            // Remove tree designation from title if present in the title itself
            let cleanTitle = series.title;
            const treeMatch = series.title.match(/^\[([^\]]+)\]\s*/);
            if (treeMatch) {
                cleanTitle = series.title.substring(treeMatch[0].length);
            }

            // Shown only while the series is muted, see applyMuteState().
            // Sits outside the title so the line clamp does not eat it.
            const clockEl = document.createElement('span');
            clockEl.className = 'mute-clock';
            clockEl.textContent = '🕐';
            clockEl.title = 'Muted, middle click the series again to clear';
            titleContainerEl.appendChild(clockEl);

            // Title (left side)
            const titleEl = document.createElement('div');
            titleEl.className = 'series-title';
            titleEl.textContent = cleanTitle;
            titleEl.title = series.title;  // Use original title with tree for tooltip
            titleEl.style.flex = '1';
            titleEl.style.minWidth = '0';
            titleContainerEl.appendChild(titleEl);

            // Badges container (right side) - stacked: tree+count on top, versions below
            const badgesContainer = document.createElement('div');
            badgesContainer.className = 'series-title-badges';

            // Top row: tree designation + patch count
            const topRow = document.createElement('div');
            topRow.style.display = 'flex';
            topRow.style.alignItems = 'center';
            topRow.style.gap = '0';

            // Add tree designation badge if present
            if (treeDesignation) {
                const treeBadge = document.createElement('span');
                treeBadge.className = 'tree-badge';
                treeBadge.textContent = treeDesignation;
                treeBadge.title = `Tree: ${treeDesignation}`;
                topRow.appendChild(treeBadge);
            }

            // Add patch count badge only if more than 1 patch
            if (series.patches.length > 1) {
                const patchCountBadge = document.createElement('span');
                patchCountBadge.className = 'patch-count-badge';
                patchCountBadge.textContent = series.patches.length;
                patchCountBadge.title = `${series.patches.length} patches in this series`;
                topRow.appendChild(patchCountBadge);
            }

            if (topRow.children.length > 0) {
                badgesContainer.appendChild(topRow);
            }

            // Bottom row: version chips
            const bottomRow = document.createElement('div');
            bottomRow.style.display = 'flex';
            bottomRow.style.alignItems = 'center';
            bottomRow.style.gap = '0';

            // Add previous version badges (clickable links to lore), then current version
            // Sort: v1, v2, v3, ..., vN (current) - left to right
            if (series.prev_versions && series.prev_versions.length > 0) {
                // Add each previous version as clickable badge
                series.prev_versions.forEach(prevVer => {
                    const prevBadge = document.createElement('a');
                    prevBadge.href = prevVer.lore_url;
                    prevBadge.target = '_blank';
                    prevBadge.className = 'tree-badge';
                    prevBadge.textContent = `v${prevVer.version}`;
                    prevBadge.title = `View version ${prevVer.version}`;
                    prevBadge.style.cursor = 'pointer';
                    prevBadge.style.textDecoration = 'none';
                    prevBadge.addEventListener('click', (e) => e.stopPropagation());
                    prevBadge.addEventListener('mouseover', () => {
                        prevBadge.style.opacity = '0.8';
                        prevBadge.style.textDecoration = 'underline';
                    });
                    prevBadge.addEventListener('mouseout', () => {
                        prevBadge.style.opacity = '1';
                        prevBadge.style.textDecoration = 'none';
                    });
                    bottomRow.appendChild(prevBadge);
                });

                // Add current version badge (not clickable)
                const versionBadge = document.createElement('span');
                versionBadge.className = 'tree-badge';
                versionBadge.textContent = `v${series.version}`;
                versionBadge.title = `Version ${series.version} (current)`;
                bottomRow.appendChild(versionBadge);
            } else if (series.version && series.version > 1) {
                // No previous versions found, but version > 1, show current version only
                const versionBadge = document.createElement('span');
                versionBadge.className = 'tree-badge';
                versionBadge.textContent = `v${series.version}`;
                versionBadge.title = `Version ${series.version}`;
                bottomRow.appendChild(versionBadge);
            }

            if (bottomRow.children.length > 0) {
                badgesContainer.appendChild(bottomRow);
            }

            titleContainerEl.appendChild(badgesContainer);

            header.appendChild(titleContainerEl);

            // Age (with weekend time on separate line)
            const ageEl = document.createElement('div');
            ageEl.className = 'series-age';

            const ageFormat = formatAgeWithWeekend(series.age_weekday_hours, series.age_weekend_hours);
            const mainAgeEl = document.createElement('div');
            mainAgeEl.textContent = ageFormat.main;
            ageEl.appendChild(mainAgeEl);

            if (ageFormat.weekend) {
                const weekendAgeEl = document.createElement('div');
                weekendAgeEl.textContent = ageFormat.weekend;
                weekendAgeEl.style.fontSize = '11px';
                weekendAgeEl.style.color = 'var(--text-secondary)';
                weekendAgeEl.style.opacity = '0.7';
                ageEl.appendChild(weekendAgeEl);
            }

            header.appendChild(ageEl);

            // Score
            const scoreEl = document.createElement('div');
            scoreEl.className = 'series-score';
            scoreEl.title = `Score: ${series.score.toFixed(2)} hours`;

            // Add emoji indicators from score lines with individual tooltips
            if (series.score_lines) {
                series.score_lines.forEach(line => {
                    if (line.emoji) {
                        const emojiSpan = document.createElement('span');
                        emojiSpan.className = 'tip';
                        emojiSpan.textContent = line.emoji;
                        emojiSpan.title = `${line.comment} (${line.adjustment >= 0 ? '+' : ''}${line.adjustment}h)`;
                        emojiSpan.style.cursor = 'help';
                        scoreEl.appendChild(emojiSpan);
                    }
                });
            }

            scoreEl.appendChild(document.createTextNode(formatScoreAsTime(series.score)));
            header.appendChild(scoreEl);

            // State + Delegates (combined column with state on top, delegates below)
            const stateDelegatesEl = document.createElement('div');
            stateDelegatesEl.className = 'series-statecol';

            // State
            const stateContainer = document.createElement('div');
            stateContainer.className = 'series-state';
            if (series.state) {
                const stateBadge = document.createElement('span');
                stateBadge.className = 'state-badge';

                // Add state-specific class
                const stateClass = 'state-' + series.state.toLowerCase().replace(/[^a-z0-9]+/g, '-');
                stateBadge.classList.add(stateClass);

                stateBadge.textContent = series.state;
                stateBadge.title = `State: ${series.state}`;
                stateContainer.appendChild(stateBadge);
            }
            stateDelegatesEl.appendChild(stateContainer);

            // Delegates
            const delegatesContainer = document.createElement('div');
            delegatesContainer.className = 'series-checks';
            if (!isUnassigned(series)) {
                series.delegates.forEach(delegate => {
                    const badge = document.createElement('span');
                    badge.className = 'delegate-badge';
                    badge.textContent = delegate;
                    badge.title = `Delegate: ${delegate}`;
                    delegatesContainer.appendChild(badge);
                });
            } else if (document.getElementById('include-unassigned').checked) {
                // Explain why the series jumped the queue
                const badge = document.createElement('span');
                badge.className = 'unassigned-badge';
                badge.textContent = 'Unassigned';
                badge.title = 'Nobody has picked this series up yet';
                delegatesContainer.appendChild(badge);
            }
            stateDelegatesEl.appendChild(delegatesContainer);

            header.appendChild(stateDelegatesEl);

            // External Reviewers and Commenters
            const reviewersEl = document.createElement('div');
            reviewersEl.className = 'series-checks series-reviewers';

            // Show reviewers who reviewed ALL patches via comment (green background)
            if (series.reviewers_full_comment && series.reviewers_full_comment.length > 0) {
                series.reviewers_full_comment.forEach(reviewer => {
                    const badge = document.createElement('span');
                    badge.className = 'reviewer-badge-comment tip';  // Light green background, green border

                    // Wrap Ⓜ and Ⓡ symbols in styled spans
                    let reviewerHtml = escapeHtml(reviewer);
                    reviewerHtml = reviewerHtml.replace(/ Ⓜ/g, ' <span class="maintainer-icon">Ⓜ</span>');
                    reviewerHtml = reviewerHtml.replace(/ Ⓡ/g, ' <span class="reviewer-icon">Ⓡ</span>');
                    badge.innerHTML = reviewerHtml;

                    // Check if reviewer is a maintainer (Ⓜ) or reviewer (Ⓡ)
                    const isMaintainer = reviewer.includes(' Ⓜ');
                    const isReviewer = reviewer.includes(' Ⓡ');
                    let suffix = '';
                    if (isMaintainer) {
                        suffix = ' (Maintainer of modified paths)';
                    } else if (isReviewer) {
                        suffix = ' (Reviewer of modified paths)';
                    }
                    badge.title = `Reviewed all patches (at least one via comment): ${reviewer}${suffix}`;
                    reviewersEl.appendChild(badge);
                });
            }

            // Show reviewers who reviewed ALL patches in original posts (gray background, green border)
            if (series.reviewers_full_original && series.reviewers_full_original.length > 0) {
                series.reviewers_full_original.forEach(reviewer => {
                    const badge = document.createElement('span');
                    badge.className = 'reviewer-badge-full tip';  // Gray background, green border

                    // Wrap Ⓜ and Ⓡ symbols in styled spans
                    let reviewerHtml = escapeHtml(reviewer);
                    reviewerHtml = reviewerHtml.replace(/ Ⓜ/g, ' <span class="maintainer-icon">Ⓜ</span>');
                    reviewerHtml = reviewerHtml.replace(/ Ⓡ/g, ' <span class="reviewer-icon">Ⓡ</span>');
                    badge.innerHTML = reviewerHtml;

                    // Check if reviewer is a maintainer (Ⓜ) or reviewer (Ⓡ)
                    const isMaintainer = reviewer.includes(' Ⓜ');
                    const isReviewer = reviewer.includes(' Ⓡ');
                    let suffix = '';
                    if (isMaintainer) {
                        suffix = ' (Maintainer of modified paths)';
                    } else if (isReviewer) {
                        suffix = ' (Reviewer of modified paths)';
                    }
                    badge.title = `Reviewed all patches (in original posts): ${reviewer}${suffix}`;
                    reviewersEl.appendChild(badge);
                });
            }

            // Then show reviewers who reviewed SOME patches (partial)
            if (series.reviewers_partial && series.reviewers_partial.length > 0) {
                series.reviewers_partial.forEach(reviewer => {
                    const badge = document.createElement('span');
                    badge.className = 'reviewer-badge-partial tip';

                    // Wrap Ⓜ and Ⓡ symbols in styled spans
                    let reviewerHtml = escapeHtml(reviewer);
                    reviewerHtml = reviewerHtml.replace(/ Ⓜ/g, ' <span class="maintainer-icon">Ⓜ</span>');
                    reviewerHtml = reviewerHtml.replace(/ Ⓡ/g, ' <span class="reviewer-icon">Ⓡ</span>');
                    badge.innerHTML = reviewerHtml;

                    // Check if reviewer is a maintainer (Ⓜ) or reviewer (Ⓡ)
                    const isMaintainer = reviewer.includes(' Ⓜ');
                    const isReviewer = reviewer.includes(' Ⓡ');
                    let suffix = '';
                    if (isMaintainer) {
                        suffix = ' (Maintainer of modified paths)';
                    } else if (isReviewer) {
                        suffix = ' (Reviewer of modified paths)';
                    }
                    badge.title = `Reviewed some patches: ${reviewer}${suffix}`;
                    reviewersEl.appendChild(badge);
                });
            }

            // Finally show commenters (people who commented without review tags)
            if (series.commenters && series.commenters.length > 0) {
                series.commenters.forEach(commenter => {
                    const badge = document.createElement('span');
                    badge.className = 'commenter-badge tip';
                    badge.textContent = commenter;
                    badge.title = `${commenter} (commented without review tag on at least one patch)`;
                    reviewersEl.appendChild(badge);
                });
            }
            header.appendChild(reviewersEl);

            // Checks, filled in by applyMuteState() below
            const checksEl = document.createElement('div');
            checksEl.className = 'series-checks series-check-summary';
            header.appendChild(checksEl);

            // Patches container
            const patchesContainer = document.createElement('div');
            patchesContainer.className = 'patches-container';

            series.patches.forEach(patch => {
                const patchRow = document.createElement('div');
                patchRow.className = 'patch-row';

                // Patch info column (name + failed checks)
                const patchInfoEl = document.createElement('div');
                patchInfoEl.className = 'patch-info';

                const nameEl = document.createElement('div');
                nameEl.className = 'patch-name';
                nameEl.textContent = patch.name;
                patchInfoEl.appendChild(nameEl);

                // Patches sent on behalf of someone else name their author
                if (patch.author) {
                    const authorEl = document.createElement('div');
                    authorEl.className = 'patch-author';
                    authorEl.textContent = `by ${patch.author}`;
                    patchInfoEl.appendChild(authorEl);
                }

                // Display failed checks as rows under patch name
                if (patch.checks_failed.length > 0) {
                    patch.checks_failed.forEach(check => {
                        // Handle both old string format and new object format
                        const isObject = typeof check === 'object';
                        const context = isObject ? check.context : check;
                        const description = isObject ? check.description : '';
                        const targetUrl = isObject ? check.target_url : '';
                        const state = isObject ? check.state : 'fail';

                        const failedCheckEl = document.createElement('div');
                        failedCheckEl.className = 'failed-check-item';
                        if (state === 'warning') {
                            failedCheckEl.classList.add('warning');
                        }

                        const contextSpan = document.createElement('span');
                        contextSpan.className = 'failed-check-context';
                        contextSpan.textContent = context;
                        failedCheckEl.appendChild(contextSpan);

                        if (description) {
                            const descSpan = document.createElement('span');
                            descSpan.className = 'failed-check-description';
                            descSpan.textContent = description;
                            failedCheckEl.appendChild(descSpan);
                        }

                        // Make clickable if URL is available
                        if (targetUrl) {
                            failedCheckEl.classList.add('clickable');
                            failedCheckEl.title = 'Click to view details';
                            failedCheckEl.addEventListener('click', (e) => {
                                e.stopPropagation(); // Don't trigger row expansion
                                window.open(targetUrl, '_blank');
                            });
                        }

                        patchInfoEl.appendChild(failedCheckEl);
                    });
                }

                patchRow.appendChild(patchInfoEl);

                // Delegate badge
                const delegateEl = document.createElement('div');
                if (patch.delegate) {
                    const delegateBadge = document.createElement('span');
                    delegateBadge.className = 'delegate-badge';
                    delegateBadge.textContent = patch.delegate;
                    delegateBadge.title = `Delegate: ${patch.delegate}`;
                    delegateEl.appendChild(delegateBadge);
                }
                patchRow.appendChild(delegateEl);

                // Reviewers and Commenters
                const reviewersEl = document.createElement('div');
                reviewersEl.className = 'series-checks';

                // Show reviewers with tags first
                if (patch.reviewers && patch.reviewers.length > 0) {
                    patch.reviewers.forEach(reviewer => {
                        // Handle both old string format and new object format
                        const isObject = typeof reviewer === 'object';
                        const name = isObject ? reviewer.name : reviewer;
                        const source = isObject ? reviewer.source : 'original';
                        const internal = isObject ? reviewer.internal : false;

                        const badge = document.createElement('span');
                        // Internal reviewers get a distinct muted style
                        if (internal) {
                            badge.className = 'reviewer-badge-internal tip';
                            badge.title = `${name} (same company as author)`;
                        } else if (source === 'original') {
                            badge.className = 'reviewer-badge-original tip';
                            badge.title = `${name} (reviewed in original patch)`;
                        } else {
                            badge.className = 'reviewer-badge-comment tip';
                            badge.title = `${name} (reviewed in comments)`;
                        }
                        badge.textContent = name;
                        reviewersEl.appendChild(badge);
                    });
                }

                // Show commenters (people who commented without review tags)
                if (patch.commenters && patch.commenters.length > 0) {
                    patch.commenters.forEach(commenter => {
                        const badge = document.createElement('span');
                        badge.className = 'commenter-badge tip';
                        badge.textContent = commenter;
                        badge.title = `${commenter} (commented without review tag)`;
                        reviewersEl.appendChild(badge);
                    });
                }

                patchRow.appendChild(reviewersEl);

                // Checks column (only missing and passing summary)
                const checksEl = document.createElement('div');
                checksEl.className = 'series-checks';

                if (patch.checks_missing.length > 0) {
                    patch.checks_missing.forEach(check => {
                        const badge = document.createElement('span');
                        badge.className = 'check-badge check-missing';
                        badge.textContent = check;
                        checksEl.appendChild(badge);
                    });
                }

                // Show passing checks summary for patch
                if (patch.checks_passing > 0) {
                    const passingBadge = document.createElement('span');
                    passingBadge.className = 'check-badge check-passing';
                    passingBadge.textContent = `✓ ${patch.checks_passing}`;
                    passingBadge.title = `${patch.checks_passing} checks passing`;
                    checksEl.appendChild(passingBadge);
                }

                patchRow.appendChild(checksEl);

                const scoreEl = document.createElement('div');
                scoreEl.className = 'patch-score';
                scoreEl.textContent = `Score: ${patch.score.toFixed(2)}`;

                if (patch.score_lines && patch.score_lines.length > 0) {
                    const commentsEl = document.createElement('div');
                    commentsEl.className = 'score-comments';
                    commentsEl.textContent = patch.score_lines.map(line => {
                        const prefix = line.emoji ? line.emoji + ' ' : '';
                        const adj = line.adjustment >= 0 ? '+' + line.adjustment : '' + line.adjustment;
                        return `${prefix}${line.comment} (${adj}h)`;
                    }).join('; ');
                    scoreEl.appendChild(commentsEl);
                }

                patchRow.appendChild(scoreEl);

                patchesContainer.appendChild(patchRow);
            });

            // Click to expand
            header.addEventListener('click', () => {
                row.classList.toggle('expanded');
                updateFoldAll();
            });

            // Middle click to mute. Links keep their usual open-in-a-new-tab
            // behavior, everything else would start an autoscroll, so the
            // default has to go
            header.addEventListener('mousedown', (e) => {
                if (e.button === 1 && !e.target.closest('a')) {
                    e.preventDefault();
                }
            });

            header.addEventListener('auxclick', (e) => {
                if (e.button !== 1 || e.target.closest('a')) {
                    return;
                }
                e.preventDefault();
                toggleMute(series, row);
            });

            row.appendChild(header);
            row.appendChild(patchesContainer);

            applyMuteState(series, row);

            return row;
        }

        function formatRelativeTime(date) {
            // Date objects store time as milliseconds since epoch (timezone-agnostic)
            // So this comparison works correctly regardless of user's local timezone
            const now = new Date();
            const diff = now - date;
            const seconds = Math.floor(diff / 1000);
            const minutes = Math.floor(seconds / 60);
            const hours = Math.floor(minutes / 60);
            const days = Math.floor(hours / 24);

            if (days > 0) {
                // Show both days and hours, e.g., "2d 5h"
                const remainingHours = hours % 24;
                if (remainingHours > 0) {
                    return `${days}d ${remainingHours}h`;
                }
                return `${days}d`;
            } else if (hours > 0) {
                return `${hours}h`;
            } else if (minutes > 0) {
                return `${minutes}m`;
            } else {
                return 'now';
            }
        }

        function formatScoreAsTime(score) {
            // Treat score as hours
            // Positive score: e.g., 25 hours = "1d 1h"
            // Negative score: e.g., -7 hours = "-7h"

            const isNegative = score < 0;
            const absScore = Math.abs(score);
            const hours = Math.floor(absScore);
            const days = Math.floor(hours / 24);
            const remainingHours = hours % 24;

            let result = '';
            if (isNegative) {
                result = '-';
            }

            if (days > 0) {
                result += `${days}d`;
                if (remainingHours > 0) {
                    result += ` ${remainingHours}h`;
                }
            } else if (hours > 0) {
                result += `${hours}h`;
            } else {
                result += '0h';
            }

            return result;
        }

        function formatTimeAsHours(hours) {
            // Format hours as "Xd Yh" or "Xh" or "Xm"
            const h = Math.floor(hours);
            const days = Math.floor(h / 24);
            const remainingHours = h % 24;
            const minutes = Math.floor((hours - h) * 60);

            if (days > 0) {
                if (remainingHours > 0) {
                    return `${days}d ${remainingHours}h`;
                }
                return `${days}d`;
            } else if (h > 0) {
                return `${h}h`;
            } else if (minutes > 0) {
                return `${minutes}m`;
            } else {
                return 'now';
            }
        }

        function formatAgeWithWeekend(weekdayHours, weekendHours) {
            // Format age as "23h (+2d)" where first part is weekday time
            // and part in brackets is weekend time
            // Returns {main: "23h", weekend: "(+2d)"} or {main: "23h", weekend: ""}

            const mainTime = formatTimeAsHours(weekdayHours);

            if (weekendHours > 0.1) {  // Only show weekend if significant (> ~6 minutes)
                const weekendTime = formatTimeAsHours(weekendHours);
                return {
                    main: mainTime,
                    weekend: `(+${weekendTime})`
                };
            } else {
                return {
                    main: mainTime,
                    weekend: ''
                };
            }
        }

        function foldAllSeries() {
            // Collapse all expanded series
            const expandedRows = document.querySelectorAll('.series-row.expanded');
            expandedRows.forEach(row => {
                row.classList.remove('expanded');
            });
            updateFoldAll();
        }

        function updateFoldAll() {
            const expanded = document.querySelector('.series-row.expanded') !== null;
            if (expanded !== seriesExpanded) {
                seriesExpanded = expanded;
                layoutFilters();
            }
        }

        function updateStats() {
            // Update stats periodically (every minute)
            setInterval(() => {
                const genTime = new Date(generatedAt);
                document.getElementById('generated-time').textContent = formatRelativeTime(genTime);
            }, 60000);
        }

        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }
    </script>
</body>
</html>
"""
