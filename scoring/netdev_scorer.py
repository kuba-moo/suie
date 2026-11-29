"""
Netdev scoring function for Suie

The scoring function receives:
- context: ScoringContext object with all patch/series information
- patch_score: PatchScore object to populate with score lines
"""

maintainer_group = {
    "Andrew Lunn <andrew@lunn.ch>",
    # DT maintainers, they should really be scoped
    "Rob Herring <robh@kernel.org>",
    "Krzysztof Kozlowski <krzk@kernel.org>",
    "Conor Dooley <conor@kernel.org>",
}

trusted_reviewer_group = {
    "Florian Fainelli <florian.fainelli@broadcom.com>",
    "Russell King <kernel@armlinux.org.uk>",
}

# Maintainers sending us pull requests, the code was reviewed in their
# tree, all we do is wait out the base delay before pulling. Only for
# sets which are mostly other people's code (UPSTREAM_PR_MIN_FORWARDED),
# their own code is scored like anyone else's.
upstream_pr_group = {
    "steffen.klassert@secunet.com",
    "pablo@netfilter.org",
    "fw@strlen.de",
    "johannes@sipsolutions.net",
    "luiz.dentz@gmail.com",
    "mkl@pengutronix.de",
}
UPSTREAM_PR_MIN_FORWARDED = 0.5

# Bots which ask the submitter for more information. Until the author (or
# anyone) posts on the series after their latest query it costs 24h. Whether
# the reply is actually in the bot's subthread doesn't matter, authors may
# answer all the bots in one place.
info_request_bots = {
    "netdev-bot+sinfo@kernel.org",
    "netdev-bot+sashiko@kernel.org",
}

def score_patch(context, patch_score):
    """
    Score a patch based on readiness to be applied

    Args:
        context: ScoringContext with patch, series, checks, comments, etc.
                 context.check_outcomes: Dict mapping expected check names to outcomes
                                        (pass/warning/fail/missing)
                 context.additional_checks: List of checks not in expected_checks config
                 context.audience: "human" for the queue, "machine" for the
                                   JSON export which gates CI results

        patch_score: PatchScore object where you can add score lines

    Returns:
        float: Score value (lower = higher priority)
    """

    # Application target for perfection is 1 day.
    score = 24
    reviewer_boost = False

    # Pull requests: nothing to score, base delay and nothing else
    if context.get_series_poster_email().strip().lower() in upstream_pr_group:
        forwarded = context.get_forwarded_share()
        if forwarded >= UPSTREAM_PR_MIN_FORWARDED:
            patch_score.add_score_line(f"Upstream PR ({forwarded:.0%} forwarded)", 0, '⭐')
            return score - context.series_age_weekday_hours

    # Someone else's code in a mostly own set from a sub-maintainer: they
    # reviewed it and answer for it, score it as theirs
    owned = context.get_poster_email().strip().lower() in upstream_pr_group and \
        context.is_forwarded()

    # Check 1: Process expected checks from configuration
    # context.check_outcomes contains the outcome for each expected check
    missing_checks = []
    failed_checks = []
    warning_checks = []

    for check_name, outcome in context.check_outcomes.items():
        if outcome == 'missing':
            missing_checks.append(check_name)
            score += 1
        elif outcome == 'fail':
            failed_checks.append(check_name)
            score += 12
        elif outcome == 'warning':
            warning_checks.append(check_name)
            score += 3

    if missing_checks:
        patch_score.add_score_line(f"Missing checks: {', '.join(missing_checks)}", len(missing_checks))
    if failed_checks:
        patch_score.add_score_line(f"Failed checks: {', '.join(failed_checks)}", 12 * len(failed_checks))
    if warning_checks:
        patch_score.add_score_line(f"Warning checks: {', '.join(warning_checks)}", 3 * len(warning_checks))

    # Check additional checks (not in expected_checks config)
    if context.additional_checks:
        additional_failed = [c['context'] for c in context.additional_checks
                           if c.get('state') in ['fail', 'warning']]
        if additional_failed:
            score += 1
            patch_score.add_score_line(f"Additional checks failed: {', '.join(additional_failed)}", 1)

    # Check 2: Author reputation affects score
    # Penalties follow the author, but the in-body From: is not authenticated,
    # so whoever sent the patch has to qualify for the new author waiver and
    # the boost. Senders vouch for the people they send patches for.
    if owned:
        author_score = context.get_poster_reviewer_score()
    else:
        author_score = context.get_author_reviewer_score()
    poster_postings = context.get_poster_postings()

    # Most newbies are LLM-happy, give then 24h of delay
    if poster_postings < 3:
        score += 24
        patch_score.add_score_line(f"New author ({poster_postings} postings)", 24, '🟠')
    elif author_score < -40:
        # Give everyone a credit of 40, most occasional posters will be slightly
        # in the red on review scores.
        score += 12
        patch_score.add_score_line(f"Author score negative ({author_score})", 12, '🔴')
    elif author_score > 50:
        reviewer_boost = context.get_poster_reviewer_score() > 50

    # Check 3: Company score
    if owned:
        company_score = context.get_poster_company_reviewer_score()
    else:
        company_score = context.get_author_company_reviewer_score()

    if company_score < 0:
        score += 24
        patch_score.add_score_line(f"Company score negative ({company_score})", 24, '🟥')

    # Check 4: Reviews
    # The sender of a patch from another company counts as a reviewer,
    # unless they are new themselves, anyone can write a From: line
    external_reviews = context.get_external_review_tags()
    if poster_postings < 3:
        external_reviews = [r for r in external_reviews if r[0] != 'forwarded-by']

    approved = False
    for _, email in external_reviews:
        for maint in maintainer_group | trusted_reviewer_group:
            approved |= email in maint

    if owned:
        patch_score.add_score_line("Forwarded by sub-maintainer", 0)
    elif approved:
        # No extra wait, ready to go!
        patch_score.add_score_line("Approved", 0)
    else:
        # "Normal" reviewers
        review_adj = 24 - 12 * min(len(external_reviews), 2)
        score += review_adj
        patch_score.add_score_line(f"{len(external_reviews)} reviews", review_adj)

    # Checks 5 to 7 all hold a series back because a discussion is live,
    # which is a reason for a person to look elsewhere for now but says
    # nothing about the submission or about who wrote it. The machine
    # audience gates the release of CI results on exactly those two things,
    # so it is not charged any of these delays.
    if context.audience == "human":
        # Check 5: Fresh comments:
        since_comment = context.time_since_last_comment_hours
        if since_comment is None:
            since_comment = 999

        if score < 48 and since_comment <= 6:
            adj = int(6 - context.time_since_last_comment_hours)
            score += adj
            score = min(score, 48)
            patch_score.add_score_line("Recent comments/review", adj)
        elif since_comment <= 2:
            adj = int(2 - context.time_since_last_comment_hours)
            score += adj
            patch_score.add_score_line("Recent comments/review", adj)

        # Check 6: Comment threads
        if context.review_comments_present:
            patch_score.add_score_line("Review comments", 48, '💬')
            score += 48

        # Check 7: Unanswered bot queries
        since_bot = context.get_time_since_bot_comment(info_request_bots)
        if since_bot is not None and since_comment > since_bot:
            patch_score.add_score_line("Unanswered bot query", 24, '🤖')
            score += 24

    if reviewer_boost:
        adj = max(0, min(12, score - 36))
        patch_score.add_score_line(f"Active reviewer ({author_score})", -adj, '🟢')
        score -= adj

    # Final: account for time spent
    score -= context.series_age_weekday_hours

    return score
