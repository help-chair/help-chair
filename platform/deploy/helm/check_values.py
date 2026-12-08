#!/usr/bin/env python3
"""Detecta claves duplicadas en los archivos de valores del chart.

YAML permite repetir una clave y se queda con la última sin avisar, así que un `workers:` repetido
puede pisar un valor existente sin que `helm lint` ni kubeconform lo noten.
Uso:  python3 check_values.py [archivos...]   (sin argumentos, revisa values*.yaml y services/*.yaml)
"""

import sys
from pathlib import Path

import yaml


class UniqueKeyLoader(yaml.SafeLoader):
    pass


def _construct_mapping(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, f"clave duplicada: {key!r}", key_node.start_mark
            )
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def main() -> int:
    chart = Path(__file__).resolve().parent / "stack"
    files = [Path(a) for a in sys.argv[1:]] or sorted(
        [*chart.glob("values*.yaml"), *chart.glob("services/*.yaml")]
    )
    failed = False
    for path in files:
        try:
            yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)  # noqa: S506
        except yaml.YAMLError as error:
            failed = True
            print(f"{path}: {error}")
    if not failed:
        print(f"OK: sin claves duplicadas en {len(files)} archivos de valores")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
