-- Crear la tabla inventory
CREATE TABLE inventory (
    product_id VARCHAR(255) PRIMARY KEY,
    quantity INTEGER,
    location VARCHAR(255),
    last_updated TIMESTAMP
);

-- Insertar datos de prueba
INSERT INTO inventory (product_id, quantity, location, last_updated) VALUES
('prod-001', 100, 'warehouse-1', NOW()),
('prod-002', 200, 'warehouse-2', NOW()),
('prod-003', 150, 'warehouse-1', NOW()),
('prod-004', 50, 'warehouse-3', NOW()),
('prod-005', 300, 'warehouse-2', NOW()),
('prod-006', 75, 'warehouse-1', NOW()),
('prod-007', 125, 'warehouse-3', NOW()),
('prod-008', 80, 'warehouse-2', NOW()),
('prod-009', 175, 'warehouse-1', NOW()),
('prod-010', 250, 'warehouse-3', NOW());