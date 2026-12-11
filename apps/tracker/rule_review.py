"""Render saved rule findings and the evidence supporting them."""

CAPTURE_REASONS = {
    "opportunity_spent": "A separate encounter was captured after the zone opportunity was spent",
    "same_provisional_identity": "This provisional Pokémon identity was already recorded",
    "first_opportunity_unresolved": "The first zone opportunity could not be resolved",
    "continuity_unverified": "The observations did not establish a separate continuous encounter",
    "shiny_bonus": "Shiny bonus applied",
    "duplicate_encounter": "The evolutionary family was already recorded as a valid capture",
    "duplicate_capture": "A different Pokémon from an already credited evolutionary family was captured",
    "duplicate_reobserved": "This provisional Pokémon identity was already recorded",
}


def context_ref(session, sequence):
    return f"session {session}, context #{sequence}"


def report_rule_review(storage):
    deaths, gaps, captures, levels = storage.get_rule_review()
    print(f"Run: {storage.run_id} ({storage.game_code}) | Saved rule review")
    if not any((deaths, gaps, captures, levels)):
        print("No saved rule findings")
    for event, session, sequence, occurred_at, identity in deaths:
        print(f"EXCLUDED | Permadeath | [{identity}] | Faint observed at {occurred_at} | "
              f"event #{event} (session {session}, inventory #{sequence})")
    for zone, session, sequence, identity, kind, evidence in gaps:
        subject = f" | [{identity}]" if identity else ""
        if kind == "observation_interrupted":
            detail = f"Observation interrupted ({evidence['reason']})"
        else:
            outcome = evidence["battle"]["outcome_status"]
            reason = evidence.get("reason")
            if reason is None:
                reason = (f"battle outcome {evidence['battle']['outcome']}" if outcome == "observed" else outcome)
            detail = f"First opportunity unresolved ({reason})"
        print(f"INDETERMINATE | Capture opportunity | {zone}{subject} | {detail} | {context_ref(session, sequence)}")
    for decision in captures:
        zone, identity = decision["zone_id"], decision["pokemon_id"]
        reason = decision["reason"]
        subject = f" | [{identity}]" if identity else ""
        evidence = context_ref(decision["session_id"], decision["sequence"])
        if "family_id" in decision:
            source = context_ref(decision["family_capture_session_id"], decision["family_capture_sequence"])
            evidence += f" | Family #{decision['family_id']} credit: {source}"
        elif decision["first_session_id"] is not None:
            source = context_ref(decision["first_session_id"], decision["first_sequence"])
            evidence += f" | First opportunity: {source}"
        print(f"{decision['status'].upper()} | Capture | {zone}{subject} | "
              f"{CAPTURE_REASONS.get(reason, reason)} | {evidence}")
    for finding in levels:
        change = finding["level_change"]
        if change is None:
            detail = f"Observed at level {finding['level']} above cap {finding['cap']}"
        else:
            detail = (f"Level {change['before']} -> {change['after']} crossed cap {finding['cap']} | "
                      f"event #{finding['level_event_id']}")
        progress = finding["progress"]
        league = "yes" if progress["league_cleared"] else "no"
        evidence = (f"{context_ref(finding['session_id'], finding['progress_sequence'])}, "
                    f"inventory #{finding['inventory_sequence']} | Badges: {progress['badge_mask']:#04x}, league cleared: {league}")
        print(f"{finding['status'].upper()} | Level cap | [{finding['pokemon_id']}] | {detail} | {evidence}")
