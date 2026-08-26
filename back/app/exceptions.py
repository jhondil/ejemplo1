class ProductNotFoundError(Exception):
    def __init__(self, product_id: int):
        self.product_id = product_id
        super().__init__(f"Producto {product_id} no encontrado")


class ModelUnavailableError(Exception):
    pass


class ModelTimeoutError(Exception):
    pass


class ModelThrottledError(Exception):
    pass


class PricingIntegrityError(Exception):
    """El contenido de `pricing.yaml` no coincide con el snapshot ya
    guardado en `pricing_snapshots` para su `pricing_version` (mismo hash,
    contenido distinto) — ver data-model.md §Historial de tarifas. Nunca se
    resuelve en silencio: detiene el arranque o el comando de operador."""

    def __init__(self, pricing_version: str):
        self.pricing_version = pricing_version
        super().__init__(
            f"El contenido de pricing.yaml no coincide con el snapshot ya "
            f"guardado para pricing_version={pricing_version}. Esto no "
            f"debería poder pasar si nadie editó pricing_snapshots a mano."
        )
