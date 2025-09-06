import json
import os
import redis
import logging

# --- Configuración ---
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# NUEVO: Lee las variables de entorno aquí, pero no te conectes aún.
REDIS_HOST = os.environ['REDIS_HOST']

# NUEVO: Inicializa la conexión como None en el ámbito global.
redis_client = None

def get_redis_connection():
    """
    Gestiona la conexión a Redis. La reutiliza si está activa,
    o crea una nueva si es necesario.
    """
    global redis_client
    if redis_client is None:
        try:
            logger.info("Connecting to Redis cache...")
            redis_client = redis.Redis(
                host=REDIS_HOST,
                port=6379,
                db=0,
                socket_connect_timeout=5 # Buena práctica añadir un timeout
            )
            # 'ping()' comprueba que la conexión está viva.
            redis_client.ping()
            logger.info("Redis connection successful.")
        except redis.exceptions.RedisError as e:
            logger.error(f"FATAL: Error connecting to Cache: {e}")
            raise e
    return redis_client


def lambda_handler(event, context):
    # Obtener el cliente de Redis (se conectará si es la primera vez)
    try:
        client = get_redis_connection()
    except redis.exceptions.RedisError:
        # Si no podemos conectar a Redis, no podemos hacer nada.
        # Levantar un error hará que SQS reintente todo el lote.
        raise

    # El evento proviene de SQS, que contiene el mensaje de SNS
    for record in event['Records']:
        try:
            # 1. Parsear el mensaje de SQS, que contiene el mensaje de SNS en el campo 'body'
            sns_message_str = record['body']
            sns_message = json.loads(sns_message_str)

            # El mensaje real de SNS está dentro de otro JSON string en el campo 'Message'
            payload = json.loads(sns_message['Message'])
            product_id = payload['product_id']

            # CONSISTENCIA: La clave debe ser idéntica a la usada en QueryInventory
            cache_key = f"inventory:{product_id}"

            # 2. Ejecutar invalidación de caché
            logger.info(f"Received invalidation request for product {product_id}. Deleting key: {cache_key}")
            # .delete() devuelve el número de claves eliminadas (0 o 1 en este caso)
            deleted_count = client.delete(cache_key)
            if deleted_count > 0:
                logger.info(f"Successfully deleted key: {cache_key}")
            else:
                logger.warning(f"Key {cache_key} did not exist in cache. No action taken.")

        except (Exception, KeyError, json.JSONDecodeError) as e:
            logger.error(f"Error processing message: {e}")
            logger.error(f"Original record that caused the error: {record}")
            # Dejar que Lambda falle para que SQS reintente el lote de mensajes.
            # Es importante configurar una Dead-Letter Queue (DLQ) en SQS
            # para capturar mensajes que fallan repetidamente.
            raise e