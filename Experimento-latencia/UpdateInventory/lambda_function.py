import json
import os
import psycopg2
import boto3
import logging

# --- Configuración ---
logger = logging.getLogger()
logger.setLevel(logging.INFO)
sns_client = boto3.client('sns')

# NUEVO: Lee las variables de entorno aquí, pero no te conectes aún.
RDS_HOST = os.environ['RDS_HOST']
RDS_USER = os.environ['RDS_USER']
RDS_PASSWORD = os.environ['RDS_PASSWORD']
RDS_DB_NAME = os.environ['RDS_DB_NAME']
SNS_TOPIC_ARN = os.environ['SNS_TOPIC_ARN']

# NUEVO: Inicializa la conexión como None en el ámbito global.
db_conn = None

def get_db_connection():
    """
    Esta función gestiona la conexión a la base de datos.
    La reutiliza si está abierta, o crea una nueva si es necesario.
    """
    global db_conn
    # psycogp2's 'closed' property: 0 = open, 1 = closed, >1 = other states
    if db_conn is None or db_conn.closed != 0:
        logger.info("Connecting to RDS database...")
        try:
            db_conn = psycopg2.connect(
                host=RDS_HOST,
                user=RDS_USER,
                password=RDS_PASSWORD,
                dbname=RDS_DB_NAME,
                port=5432,
                connect_timeout=5  # Añadir un timeout es buena práctica
            )
            logger.info("RDS connection successful.")
        except psycopg2.Error as e:
            logger.error(f"FATAL: Error connecting to RDS: {e}")
            # Si la conexión falla, no podemos continuar.
            raise e 
    return db_conn


def lambda_handler(event, context):
    try:
        # 1. Obtener parámetros de la petición
        product_id = event['pathParameters']['product_id']
        
        # NUEVO: Obtener la nueva cantidad desde el body del request, como en un caso real.
        body = json.loads(event.get('body', '{}'))
        new_quantity = body.get('quantity')
        
        if new_quantity is None:
             return {'statusCode': 400, 'body': json.dumps({'message': 'Missing "quantity" in request body'})}

    except (KeyError, json.JSONDecodeError):
        return {'statusCode': 400, 'body': json.dumps({'message': 'Invalid request parameters or body'})}

    # 2. Conectarse a la base de datos (usando la función auxiliar)
    try:
        conn = get_db_connection()
    except psycopg2.Error:
        return {'statusCode': 503, 'body': json.dumps({'message': 'Service temporarily unavailable due to DB connection issues'})}

    # 3. Actualizar la base de datos
    try:
        # 'with' asegura que el cursor se cierre automáticamente
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE inventory SET quantity = %s, last_updated = NOW() WHERE product_id = %s",
                (new_quantity, product_id)
            )
            # Verificar si alguna fila fue actualizada
            if cursor.rowcount == 0:
                conn.rollback()
                logger.warning(f"Product {product_id} not found for update.")
                return {'statusCode': 404, 'body': json.dumps({'message': f'Product {product_id} not found'})}
            
            conn.commit()
        logger.info(f"RDS updated for product {product_id}. New quantity: {new_quantity}")

    except psycopg2.Error as e:
        logger.error(f"RDS update failed: {e}")
        conn.rollback()
        return {'statusCode': 500, 'body': json.dumps({'message': 'Database update error'})}

    # 4. Publicar evento de invalidación en SNS
    try:
        message_body = json.dumps({'product_id': product_id, 'action': 'update'})
        sns_client.publish(
            TopicArn=SNS_TOPIC_ARN,
            Message=message_body,
            MessageAttributes={
                'productId': {
                    'DataType': 'String',
                    'StringValue': product_id
                }
            }
        )
        logger.info(f"Invalidation event published to SNS for product {product_id}")

    except Exception as e:
        # Esta es una decisión de diseño: la actualización fue exitosa incluso si la notificación falla.
        # En un sistema crítico, se podrían implementar reintentos o un patrón de "outbox".
        logger.error(f"SNS publish failed but transaction is considered successful. Error: {e}")

    return {
        'statusCode': 200,
        'body': json.dumps({'message': f'Product {product_id} updated successfully', 'new_quantity': new_quantity})
    }