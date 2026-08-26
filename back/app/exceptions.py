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


class PricingSlotMismatchError(Exception):
    """Los slots declarados en `models.yaml` y las claves de `rates` en
    `pricing.yaml` no coinciden exactamente. Sin esta verificación, un
    error de tipeo en un nombre de slot hace que `PricingConfig.rate_for()`
    devuelva `None` en silencio y el costo de ese slot salga
    `no_calculable` como si fuera una decisión legítima (Constitución VII)
    en vez de un archivo de configuración mal escrito — dos cosas
    distintas que esta excepción evita confundir."""

    def __init__(self, slots_sin_tarifa: set, claves_sin_slot: set):
        self.slots_sin_tarifa = slots_sin_tarifa
        self.claves_sin_slot = claves_sin_slot
        partes = []
        if slots_sin_tarifa:
            partes.append(
                f"slots de models.yaml sin tarifa en pricing.yaml: {sorted(slots_sin_tarifa)}"
            )
        if claves_sin_slot:
            partes.append(
                f"claves de pricing.yaml sin slot en models.yaml: {sorted(claves_sin_slot)}"
            )
        super().__init__("models.yaml y pricing.yaml no cuadran — " + "; ".join(partes))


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
