"""State manager for tracking series, patches, checks, and comments"""

import logging
import re
from typing import Dict, List, Optional, Set, Tuple
from datetime import datetime, timedelta, timezone
from collections import defaultdict


logger = logging.getLogger(__name__)

# Senders whose mail is never discussion. Their comments are set aside as they
# arrive, so nothing reading the regular comment lists (review tags, commenter
# badges, time since the last comment) ever sees them. The scorer can still
# ask for them on their own, some of the bots want an answer from the author.
IGNORED_COMMENTERS = re.compile(r'netdev-bot(\+[^@]*)?@kernel\.org', re.IGNORECASE)


def _split_ignored_comments(comments: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    """Separate comments posted by senders we do not count as discussion"""
    kept = []
    ignored = []
    for comment in comments:
        email = (comment.get('submitter') or {}).get('email') or ''
        if IGNORED_COMMENTERS.fullmatch(email.strip().strip('<>')):
            logger.debug("Ignoring comment from %s", email)
            ignored.append(comment)
            continue
        kept.append(comment)
    return kept, ignored


class StateManager:
    """Manages the in-memory state of patches, series, checks, and comments"""

    def __init__(self, ignored_checks: Optional[List[str]] = None):
        """
        Initialize the state manager

        Args:
            ignored_checks: Check contexts to drop as they arrive, so nothing
                downstream (scoring, the queue badges, the missing check list)
                ever sees them
        """
        self.ignored_checks: Set[str] = set(ignored_checks or [])

        # Core objects
        self.series: Dict[int, Dict] = {}  # series_id -> series data
        self.patches: Dict[int, Dict] = {}  # patch_id -> patch data
        # patch_id -> list of checks
        self.checks: Dict[int, List[Dict]] = defaultdict(list)
        # patch_id -> list of comments
        self.patch_comments: Dict[int, List[Dict]] = defaultdict(list)
        self.cover_letters: Dict[int, Dict] = {}  # cover_id -> cover data
        # cover_id -> list of comments
        self.cover_comments: Dict[int, List[Dict]] = defaultdict(list)
        # Same as the two above, for comments from IGNORED_COMMENTERS
        self.ignored_patch_comments: Dict[int, List[Dict]] = defaultdict(list)
        self.ignored_cover_comments: Dict[int, List[Dict]] = defaultdict(list)

        # Tracking
        self.last_event_id: Optional[int] = None
        self.last_state_event_id: Optional[int] = None
        self.last_mail_event_ids: Dict[str, int] = {}  # category -> event_id
        self.last_update: Optional[datetime] = None
        self.active_series_ids: Set[int] = set()

        # Events the patch-state-changed poll has seen and the full event poll
        # has not confirmed yet: event_id -> time we first saw it
        self.pending_confirmations: Dict[int, datetime] = {}

    def add_series(self, series_data: Dict):
        """Add or update a series"""
        series_id = series_data['id']
        self.series[series_id] = series_data

        # Track as active if received_all is True and not too old
        if series_data.get('received_all', False):
            self.active_series_ids.add(series_id)

        logger.debug("Added/updated series %d: %s",
                    series_id, series_data.get('name', 'N/A'))

    def add_patch(self, patch_data: Dict):
        """Add or update a patch"""
        patch_id = patch_data['id']
        self.patches[patch_id] = patch_data
        logger.debug("Added/updated patch %d: %s",
                    patch_id, patch_data.get('name', 'N/A'))

    def _drop_ignored_checks(self, checks: List[Dict]) -> List[Dict]:
        """Filter out checks whose context the configuration tells us to ignore"""
        kept = []
        for check in checks:
            context = (check.get('context') or '').strip()
            if context in self.ignored_checks:
                logger.debug("Ignoring check %s", context)
                continue
            kept.append(check)
        return kept

    def add_check(self, patch_id: int, check_data: Dict):
        """Add a check for a patch"""
        if not self._drop_ignored_checks([check_data]):
            return
        self.checks[patch_id].append(check_data)
        logger.debug("Added check for patch %d: %s - %s", patch_id,
                    check_data.get('context', 'N/A'),
                    check_data.get('state', 'N/A'))

    def set_checks(self, patch_id: int, checks: List[Dict]):
        """Set all checks for a patch (replacing existing)"""
        checks = self._drop_ignored_checks(checks)
        self.checks[patch_id] = checks
        logger.debug("Set %d checks for patch %d", len(checks), patch_id)

    def add_patch_comment(self, patch_id: int, comment_data: Dict):
        """Add a comment for a patch"""
        kept, ignored = _split_ignored_comments([comment_data])
        self.patch_comments[patch_id].extend(kept)
        self.ignored_patch_comments[patch_id].extend(ignored)
        logger.debug("Added comment for patch %d", patch_id)

    def set_patch_comments(self, patch_id: int, comments: List[Dict]):
        """Set all comments for a patch (replacing existing)"""
        comments, self.ignored_patch_comments[patch_id] = _split_ignored_comments(comments)
        self.patch_comments[patch_id] = comments
        logger.debug("Set %d comments for patch %d", len(comments), patch_id)

    def add_cover_letter(self, cover_data: Dict):
        """Add or update a cover letter"""
        cover_id = cover_data['id']
        self.cover_letters[cover_id] = cover_data
        logger.debug("Added/updated cover letter %d", cover_id)

    def add_cover_comment(self, cover_id: int, comment_data: Dict):
        """Add a comment for a cover letter"""
        kept, ignored = _split_ignored_comments([comment_data])
        self.cover_comments[cover_id].extend(kept)
        self.ignored_cover_comments[cover_id].extend(ignored)
        logger.debug("Added comment for cover letter %d", cover_id)

    def set_cover_comments(self, cover_id: int, comments: List[Dict]):
        """Set all comments for a cover letter (replacing existing)"""
        comments, self.ignored_cover_comments[cover_id] = _split_ignored_comments(comments)
        self.cover_comments[cover_id] = comments
        logger.debug("Set %d comments for cover letter %d", len(comments), cover_id)

    def get_series_patches(self, series_id: int) -> List[Dict]:
        """Get all patches for a series"""
        patches = []
        series = self.series.get(series_id)
        if not series:
            return patches

        # Get patch IDs from the series
        patch_refs = series.get('patches', [])
        for patch_ref in patch_refs:
            patch_id = patch_ref.get('id')
            if patch_id and patch_id in self.patches:
                patches.append(self.patches[patch_id])

        return patches

    def get_patch_checks(self, patch_id: int) -> List[Dict]:
        """Get all checks for a patch"""
        return self.checks.get(patch_id, [])

    def get_patch_comments(self, patch_id: int) -> List[Dict]:
        """Get all comments for a patch"""
        return self.patch_comments.get(patch_id, [])

    def get_ignored_patch_comments(self, patch_id: int) -> List[Dict]:
        """Get the comments from IGNORED_COMMENTERS for a patch"""
        return self.ignored_patch_comments.get(patch_id, [])

    def get_cover_letter(self, series_id: int) -> Optional[Dict]:
        """Get the cover letter for a series"""
        series = self.series.get(series_id)
        if not series:
            return None

        cover_ref = series.get('cover_letter')
        if not cover_ref:
            return None

        cover_id = cover_ref.get('id')
        return self.cover_letters.get(cover_id)

    def get_cover_comments(self, cover_id: int) -> List[Dict]:
        """Get all comments for a cover letter"""
        return self.cover_comments.get(cover_id, [])

    def get_ignored_cover_comments(self, cover_id: int) -> List[Dict]:
        """Get the comments from IGNORED_COMMENTERS for a cover letter"""
        return self.ignored_cover_comments.get(cover_id, [])

    def get_active_series(self, lookback_days: int = 7) -> List[Dict]:
        """
        Get all active series within the lookback period

        Args:
            lookback_days: Number of days to look back

        Returns:
            List of active series, sorted by date (newest first)
        """
        cutoff = datetime.utcnow() - timedelta(days=lookback_days)
        active = []

        for series_id in self.active_series_ids:
            series = self.series.get(series_id)
            if not series:
                continue

            # Parse the date
            date_str = series.get('date')
            if not date_str:
                continue

            try:
                # Parse ISO8601 date
                series_date = datetime.fromisoformat(date_str.replace('Z', '+00:00'))

                # Check if within lookback period
                if series_date >= cutoff:
                    active.append(series)
            except (ValueError, AttributeError) as e:
                logger.warning("Failed to parse date for series %d: %s", series_id, e)

        # Sort by date, newest first
        active.sort(key=lambda s: s.get('date', ''), reverse=True)
        return active

    def is_series_inactive(self, series_id: int) -> bool:
        """
        Check if a series is inactive.
        A series is active only if at least one patch is in an active state.
        Active states are: new, under-review

        Args:
            series_id: Series ID to check

        Returns:
            True if series is inactive, False otherwise
        """
        patches = self.get_series_patches(series_id)
        if not patches:
            return False

        # Define active states - series is active only if at least one patch is in these states
        active_states = {'new', 'under-review', 'needs-ack'}

        for patch in patches:
            # Skip archived patches
            if patch.get('archived', False):
                continue

            # Check if patch is in an active state
            state = patch.get('state', '').lower()
            if state in active_states:
                return False  # Found an active patch, series is active

        # No active patches found, series is inactive
        return True

    def get_stats(self) -> Dict:
        """Get statistics about the current state"""
        return {
            'series_count': len(self.series),
            'active_series_count': len(self.active_series_ids),
            'patches_count': len(self.patches),
            'checks_count': sum(len(checks) for checks in self.checks.values()),
            'patch_comments_count': sum(len(comments) for comments in self.patch_comments.values()),
            'cover_letters_count': len(self.cover_letters),
            'cover_comments_count': sum(len(comments) for comments in self.cover_comments.values()),
            'last_event_id': self.last_event_id,
            'last_state_event_id': self.last_state_event_id,
            'last_mail_event_ids': dict(self.last_mail_event_ids),
            'pending_confirmations': len(self.pending_confirmations),
            'last_update': self.last_update.isoformat() if self.last_update else None
        }

    def update_last_event(self, event_id: int, event_date: Optional[str] = None):
        """
        Update the last processed event ID and date

        Args:
            event_id: Event ID
            event_date: ISO 8601 date string from the event (optional)
        """
        self.last_event_id = event_id

        # If event_date is provided, use it; otherwise use current time
        if event_date:
            try:
                # Parse the event date
                if event_date.endswith("Z"):
                    self.last_update = datetime.fromisoformat(event_date.replace("Z", "+00:00"))
                else:
                    self.last_update = datetime.fromisoformat(event_date)
                # Convert to UTC if needed
                if self.last_update.tzinfo is None:
                    self.last_update = self.last_update.replace(tzinfo=None)
                    self.last_update = datetime.utcnow()  # Fallback to UTC now
                else:
                    # Convert to UTC for consistent comparisons
                    self.last_update = self.last_update.astimezone(timezone.utc).replace(tzinfo=None)
            except (ValueError, AttributeError):
                # If parsing fails, use current time
                self.last_update = datetime.utcnow()
        else:
            self.last_update = datetime.utcnow()

    def update_last_state_event(self, event_id: int):
        """
        Update the last processed patch-state-changed event ID

        The two polls walk the same ID sequence through different filters, so
        they keep separate watermarks. Sharing one would let the faster poll
        advance the slower poll past events it never saw.

        Args:
            event_id: Event ID
        """
        self.last_state_event_id = event_id

    def add_pending_confirmation(self, event_id: int):
        """
        Record a state change event we expect the full event poll to report

        Args:
            event_id: Event ID
        """
        self.pending_confirmations.setdefault(event_id, datetime.utcnow())

    def confirm_event(self, event_id: int) -> bool:
        """
        Mark an event as seen by the full event poll

        Args:
            event_id: Event ID

        Returns:
            True if the event was awaiting confirmation, False otherwise
        """
        return self.pending_confirmations.pop(event_id, None) is not None

    def expire_pending_confirmations(self, max_age_hours: float = 1) -> List[int]:
        """
        Drop confirmations we have been waiting on for too long

        Args:
            max_age_hours: How long to wait before giving up on an event

        Returns:
            The event IDs that were dropped, lowest first
        """
        cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)
        expired = sorted(event_id
                         for event_id, seen in self.pending_confirmations.items()
                         if seen < cutoff)

        for event_id in expired:
            del self.pending_confirmations[event_id]

        return expired
