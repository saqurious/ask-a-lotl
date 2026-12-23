"""Collect the streamed events into the map that is stored."""


class MapRecorder:
    def __init__(self) -> None:
        self.snapshot: dict = {"terms": [], "works": [], "warnings": [], "hub": "",
                               "notice": "", "clusters": []}

    def feed(self, name: str, data: dict) -> None:
        if name == "papers":
            warnings = list(data["warnings"])
            if data["stale"]:
                warnings.append("The search service could not be reached, "
                                "so these are saved results.")
            self.snapshot.update(terms=data["terms"], works=data["works"], warnings=warnings)
        elif name == "clusters":
            self.snapshot.update(
                hub=data["hub"], notice=data["notice"],
                clusters=[{**c, "gap": None, "note": ""} for c in data["clusters"]])
        elif name == "gap":
            for cluster in self.snapshot["clusters"]:
                if cluster["id"] == data["cluster_id"]:
                    cluster.update(gap=data["gap"], note=data["note"])
