import json
import os
import redis
import psycopg2
import logging
import time

# --- Configuración de Logging ---
# Es una buena práctica inicializar el logger una sola vez.
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# --- Variables Globales para Conexiones ---
# Se declaran aquí para que puedan ser reutilizadas en invocaciones "cálidas".
# Se inicializarán dentro del handler.
redis_client = None
db_conn = None

def lambda_handler(event, context):
    """
    Función principal que maneja las peticiones para consultar el inventario.
    Utiliza un patrón "cache-aside" con Redis y RDS.
    """
    global redis_client, db_conn

    # --- INICIALIZACIÓN DE CONEXIONES CON MANEJO DE ERRORES SEPARADO ---

    # 1. Intentar conectar a Redis (solo en cold starts o si la conexión se pierde)
    if not redis_client:
        logger.info("Initializing new Redis connection...")
        try:
            redis_host = os.environ['REDIS_HOST']
            # Se añade un timeout para evitar que la función se quede colgada
            redis_client = redis.Redis(
                host=redis_host,
                port=6379,
                db=0,
                decode_responses=True,
                socket_connect_timeout=5
            )
            redis_client.ping() # Verifica que la conexión está viva
            logger.info("Redis connection successful.")
        except Exception as e:
            logger.error(f"FATAL: Error connecting to REDIS: {e}")
            # Devuelve un error claro y específico
            return {
                'statusCode': 503,
                'body': json.dumps({'message': f"Service temporarily unavailable due to REDIS connection issues: {e}"})
            }

    # 2. Intentar conectar a RDS (solo en cold starts o si la conexión se pierde)
    if not db_conn:
        logger.info("Initializing new RDS connection...")
        try:
            db_conn = psycopg2.connect(
                host=os.environ['RDS_HOST'],
                user=os.environ['RDS_USER'],
                password=os.environ['RDS_PASSWORD'],
                dbname=os.environ['RDS_DB_NAME'],
                port=5432,
                connect_timeout=5 # Timeout para la conexión
            )
            logger.info("RDS connection successful.")
        except Exception as e:
            logger.error(f"FATAL: Error connecting to RDS: {e}")
            # Devuelve un error claro y específico
            return {
                'statusCode': 503,
                'body': json.dumps({'message': f"Service temporarily unavailable due to RDS connection issues: {e}"})
            }


    # --- LÓGICA PRINCIPAL DE LA FUNCIÓN ---
    try:
        product_id = event['pathParameters']['product_id']
        cache_key = f"inventory:{product_id}"
    except KeyError:
        return {'statusCode': 400, 'body': json.dumps({'message': 'Missing product_id parameter'})}

    # 3. Intentar leer desde Redis (Cache Hit)
    start_time = time.time()
    try:
        cached_data = redis_client.get(cache_key)
        if cached_data:
            latency = (time.time() - start_time) * 1000
            logger.info(f"CACHE HIT for product {product_id}. Latency: {latency:.2f} ms")
            return {
                'statusCode': 200,
                'headers': { 'X-Cache-Status': 'HIT' }, # AÑADIDO
                'body': cached_data 
            }

    except redis.exceptions.RedisError as e:
        logger.warning(f"Redis GET failed for key {cache_key}: {e}. Proceeding to DB fallback.")

    # 4. Leer desde RDS (Cache Miss)
    logger.info(f"CACHE MISS for product {product_id}. Querying RDS.")
    try:
        # 'with' asegura que el cursor se cierre automáticamente
        with db_conn.cursor() as cursor:
            cursor.execute("SELECT product_id, quantity, location, last_updated FROM inventory WHERE product_id = %s", (product_id,))
            record = cursor.fetchone()
        
        # Cierra la transacción actual. Es importante para liberar la conexión al pool.
        db_conn.commit()

        if not record:
            return {'statusCode': 404, 'body': json.dumps({'message': 'Product not found'})}

        result = {
            'product_id': record[0],
            'quantity': record[1],
            'location': record[2],
            'last_updated': str(record[3]) # Convertir datetime a string para JSON
        }
        result_json = json.dumps(result)

    except psycopg2.Error as e:
        logger.error(f"RDS query failed: {e}")
        # Deshace la transacción en caso de error para no dejarla abierta
        db_conn.rollback()
        return {'statusCode': 500, 'body': json.dumps({'message': 'Database error'})}

    # 5. Poblar la caché para futuras lecturas
    try:
        # Se establece un TTL (Time To Live) de 10 minutos (600 segundos)
        redis_client.setex(cache_key, 600, result_json)
        logger.info(f"Cache populated for product {product_id}.")
    except redis.exceptions.RedisError as e:
        logger.warning(f"Redis SET failed for key {cache_key}: {e}")

    return {
        'statusCode': 200,
        'headers': { 'X-Cache-Status': 'MISS' }, # AÑADIDO
        'body': result_json
    }