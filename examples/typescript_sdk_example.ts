import { PerpetuaClient } from '@perpetua/sdk';

const client = new PerpetuaClient({ token: '<YOUR_API_KEY>' });
client.startWorkflow('billing_workflow', { customer_id: '123' });
