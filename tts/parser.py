import json


def load_save(path):

    with open(path, "r", encoding="utf8") as f:
        return json.load(f)
