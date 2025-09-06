import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend, Rate, Counter } from 'k6/metrics';

// --- Métricas Personalizadas ---
const GetLatency = new Trend('get_inventory_latency');
const PostLatency = new Trend('update_inventory_latency');
const ErrorRate = new Rate('error_rate');
const CacheHitRate = new Rate('cache_hit_rate'); // AHORA ES UN RATE, MÁS ÚTIL

// --- Opciones de Prueba ---
export const options = {
    stages: [
        { duration: '10s', target: 50 },
        { duration: '30s', target: 50 },
        { duration: '10s', target: 100 },
        { duration: '20s', target: 50 },
        { duration: '10s', target: 0 },
    ],
    thresholds: {
        'get_inventory_latency': ['p(95) < 2000'],
        'error_rate': ['rate < 0.05'],
        'cache_hit_rate': ['rate > 0.80'], // NUEVO: Hipótesis > 80% de cache hits en carga sostenida
    },
};

// --- IDs de Producto para Probar (Ajusta según tus datos de prueba) ---
const productIds = ['prod-001', 'prod-002', 'prod-003', 'prod-004', 'prod-005'];
const API_BASE_URL = 'https://tuq5j74h39.execute-api.us-east-1.amazonaws.com/prod'; // Reemplaza con tu URL

// --- Escenario 1: Lectura de Inventario (95% del tráfico) ---
function readInventory() {
    const productId = productIds[Math.floor(Math.random() * productIds.length)];
    const url = `${API_BASE_URL}/inventory/${productId}`;

    const res = http.get(url);

    GetLatency.add(res.timings.duration);
    const success = check(res, {
        'GET status is 200': (r) => r.status === 200,
    });
    
    // NUEVO: Verificar el encabezado de la caché
    const isCacheHit = res.headers['X-Cache-Status'] === 'HIT';
    CacheHitRate.add(isCacheHit);

    if (!success) {
        ErrorRate.add(1);
    }
    sleep(Math.random() * 2 + 0.5);
}

// --- Escenario 2: Actualización de Inventario (5% del tráfico) ---
function updateInventory() {
    const productId = productIds[Math.floor(Math.random() * productIds.length)];
    const url = `${API_BASE_URL}/inventory/${productId}`;
    
    // CORREGIDO: Añadir un body y encabezados
    const payload = JSON.stringify({
        quantity: Math.floor(Math.random() * 100) + 1, // Nueva cantidad aleatoria entre 1 y 100
    });
    const params = {
        headers: {
            'Content-Type': 'application/json',
        },
    };

    const res = http.post(url, payload, params);

    PostLatency.add(res.timings.duration);
    const success = check(res, {
        'POST status is 200': (r) => r.status === 200,
    });
    if (!success) {
        ErrorRate.add(1);
    }
    sleep(Math.random() * 5 + 5);
}

// --- Ejecución Principal ---
export default function () {
    // Distribución de carga: 95% lecturas, 5% escrituras
    if (__VU % 20 === 0) {
        updateInventory();
    } else {
        readInventory();
    }
}