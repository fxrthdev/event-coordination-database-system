-- Run backend/migrate_payment_status.py to decrypt and normalize existing values first.
ALTER TABLE client_payments
MODIFY COLUMN payment_status
ENUM('Pending', 'Partially Paid', 'Paid', 'Overdue')
NOT NULL;
