"""Pokemon party event detection."""

from copy import deepcopy


def pokemon_id(pokemon):
    """Return a provisional persistent Pokemon identity."""

    return f"{pokemon['ot_id']:08X}:{pokemon['pid']:08X}"


class PartyEventDetector:

    def __init__(self):
        self.previous = None
        self.last_sequence = None

    def observe(self, message):

        sequence = message["sequence"]
        party = message["party"]

        if type(sequence) is not int or sequence < 1:
            raise ValueError("Invalid sequence")

        if not isinstance(party, list) or len(party) > 6:
            raise ValueError("Invalid party")

        current = {
            pokemon_id(p): p for p in party
        }

        if len(current) != len(party):
            raise ValueError("Duplicate Pokemon identity")

        for p in party:
            for field in ("slot", "species", "level", "hp"):
                if type(p[field]) is not int:
                    raise ValueError(f"Invalid {field}")

            if not isinstance(p["moves"], list):
                raise ValueError("Invalid moves")

        events = []

        def emit(kind, identity=None, **data):

            event = {
                "type": kind,
                "sequence": sequence,
                "data": data
            }

            if identity is not None:
                event["pokemon_id"] = identity

            events.append(event)

        previous = self.previous

        # First snapshot

        if previous is None:

            emit(
                "PARTY_INITIALIZED",
                size=len(current)
            )

        # Ignore duplicate or older snapshots

        elif sequence <= self.last_sequence:
            return []

        # Detect missing snapshots

        elif sequence != self.last_sequence + 1:

            emit(
                "SNAPSHOT_GAP",
                expected=self.last_sequence + 1,
                received=sequence
            )

        else:

            for identity, p in current.items():

                # Pokemon entered the party

                if identity not in previous:

                    emit(
                        "POKEMON_JOINED_PARTY",
                        identity,
                        species=p["species"],
                        slot=p["slot"]
                    )

                    continue

                old = previous[identity]

                # Attribute changes

                fields = (
                    ("hp", "POKEMON_HP_CHANGED"),
                    ("level", "POKEMON_LEVEL_CHANGED"),
                    ("species", "POKEMON_SPECIES_CHANGED"),
                    ("moves", "POKEMON_MOVES_CHANGED"),
                )

                for field, kind in fields:

                    if old[field] != p[field]:

                        emit(
                            kind,
                            identity,
                            before=old[field],
                            after=p[field]
                        )

                # Pokemon fainted

                if old["hp"] > 0 and p["hp"] == 0:

                    emit(
                        "POKEMON_FAINTED",
                        identity
                    )

                # Pokemon revived

                elif old["hp"] == 0 and p["hp"] > 0:

                    emit(
                        "POKEMON_REVIVED",
                        identity
                    )

            # Pokemon left the party

            for identity, p in previous.items():

                if identity not in current:

                    emit(
                        "POKEMON_LEFT_PARTY",
                        identity,
                        species=p["species"],
                        slot=p["slot"]
                    )

            # Party order changed

            if previous.keys() == current.keys():

                old_order = sorted(
                    previous,
                    key=lambda k: previous[k]["slot"]
                )

                new_order = sorted(
                    current,
                    key=lambda k: current[k]["slot"]
                )

                if old_order != new_order:

                    emit(
                        "PARTY_REORDERED",
                        before=old_order,
                        after=new_order
                    )

        self.previous = deepcopy(current)
        self.last_sequence = sequence

        return events