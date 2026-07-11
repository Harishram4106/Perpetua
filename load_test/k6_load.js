import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 50 },  // Ramp-up to 50 users over 30s
    { duration: '1m', target: 100 },  // Ramp-up to 100 users over 1m
    { duration: '2m', target: 1000 }, // Peak load 1000 users over 2m
    { duration: '30s', target: 0 },   // Ramp-down to 0 users
  ],
  thresholds: {
    http_req_duration: ['p(95)<500', 'p(99)<1500'], // 95% of requests must complete below 500ms
    http_req_failed: ['rate<0.01'],                 // less than 1% of requests should fail
  },
};

const API_BASE_URL = __ENV.API_URL || 'http://localhost:8000';
const JWT_TOKEN = __ENV.JWT_TOKEN || 'test-token'; // Override via env var

export default function () {
  const params = {
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${JWT_TOKEN}`,
    },
  };

  const payload = JSON.stringify({
    name: 'k6-load-test',
    definition: {
      steps: [
        {
          id: '1',
          action: 'sleep',
          parameters: { duration: 1 }
        }
      ]
    }
  });

  // Step 1: Start Workflow
  const startRes = http.post(`${API_BASE_URL}/api/v1/workflows/`, payload, params);
  
  check(startRes, {
    'start workflow status is 201 or 200': (r) => r.status === 201 || r.status === 200,
    'has execution_id': (r) => {
        try {
            return JSON.parse(r.body).execution_id !== undefined;
        } catch(e) {
            return false;
        }
    }
  });

  if (startRes.status === 201 || startRes.status === 200) {
    const executionId = JSON.parse(startRes.body).execution_id;
    
    // Step 2: Poll Workflow Status (Wait for completion)
    let isComplete = false;
    for (let i = 0; i < 5; i++) {
      sleep(1); // Wait 1 second before polling
      const pollRes = http.get(`${API_BASE_URL}/api/v1/executions/${executionId}`, params);
      
      check(pollRes, {
        'poll status is 200': (r) => r.status === 200,
      });
      
      if (pollRes.status === 200) {
        const body = JSON.parse(pollRes.body);
        if (body.status === 'COMPLETED' || body.status === 'FAILED') {
          isComplete = true;
          break;
        }
      }
    }
    
    check(isComplete, {
      'workflow completed within 5 seconds': (c) => c === true,
    });
  }

  sleep(1); // User think time
}
