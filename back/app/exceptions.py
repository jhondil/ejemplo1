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
