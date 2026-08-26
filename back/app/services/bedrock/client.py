"""Cliente base de Bedrock Runtime (`boto3`) — el único punto del proyecto
que invoca `invoke_model`. Ningún servicio de negocio llama a `boto3`
directamente; todos pasan por `BedrockClient.invoke_model()`.

Es también el único lugar del proyecto que reintenta una llamada a Bedrock,
y solo ante *throttling* (backoff exponencial, tope de intentos —
contracts/api.md §"Dónde vive el reintento ante throttling"). Si los
reintentos se agotan, propaga `ModelThrottledError` sin envolver, para que
los manejadores de excepción globales (T006) y el mapeo de errores de
streaming (T021) la traduzcan a `model_throttled`. Cualquier otro fallo del
proveedor (no disponible, timeout) se traduce de inmediato, sin reintento
propio.
"""

import json
import time
from collections.abc import Callable

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError, ConnectTimeoutError, ReadTimeoutError

from app.exceptions import ModelThrottledError, ModelTimeoutError, ModelUnavailableError

# Códigos de error de Bedrock que representan *throttling* — el único caso
# que este cliente reintenta internamente.
THROTTLING_ERROR_CODES = frozenset(
    {"ThrottlingException", "TooManyRequestsException", "ServiceQuotaExceededException"}
)

# Códigos de error de Bedrock que representan un timeout del lado del
# proveedor (distinto de un timeout de conexión/lectura del propio cliente
# HTTP, que boto3 reporta como excepción de transporte, no como ClientError).
TIMEOUT_ERROR_CODES = frozenset({"ModelTimeoutException"})

DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_DELAY_SECONDS = 1.0


class BedrockClient:
    def __init__(
        self,
        *,
        region_name: str,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_delay_seconds: float = DEFAULT_BASE_DELAY_SECONDS,
        boto_client=None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        # `retries={"max_attempts": 0}` desactiva el reintento propio de
        # botocore: el único reintento de este proyecto ante Bedrock es el
        # de abajo, explícito y limitado a throttling.
        self._client = boto_client or boto3.client(
            "bedrock-runtime",
            region_name=region_name,
            config=BotoConfig(retries={"max_attempts": 0}),
        )
        self._max_retries = max_retries
        self._base_delay_seconds = base_delay_seconds
        self._sleep = sleep_fn

    def invoke_model(self, *, model_id: str, body: dict) -> dict:
        """Invoca `model_id` con `body` (serializado a JSON) y devuelve el
        cuerpo de la respuesta ya parseado como `dict`. Cada adaptador de
        `services/bedrock/adapters/` sabe cómo normalizar ese `dict` a un
        `UsageRecord` según la familia de modelo."""
        payload = json.dumps(body).encode("utf-8")
        attempt = 0
        while True:
            try:
                response = self._client.invoke_model(
                    modelId=model_id,
                    body=payload,
                    contentType="application/json",
                    accept="application/json",
                )
                return json.loads(response["body"].read())
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code in THROTTLING_ERROR_CODES:
                    attempt += 1
                    if attempt > self._max_retries:
                        raise ModelThrottledError(
                            f"{model_id}: throttling tras {attempt - 1} reintento(s)"
                        ) from exc
                    self._sleep(self._base_delay_seconds * (2 ** (attempt - 1)))
                    continue
                if code in TIMEOUT_ERROR_CODES:
                    raise ModelTimeoutError(f"{model_id}: {code}") from exc
                raise ModelUnavailableError(f"{model_id}: {code or exc}") from exc
            except (ConnectTimeoutError, ReadTimeoutError) as exc:
                raise ModelTimeoutError(f"{model_id}: timeout de conexión") from exc
            except BotoCoreError as exc:
                raise ModelUnavailableError(f"{model_id}: {exc}") from exc
