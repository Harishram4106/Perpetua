import os
import yaml

MANIFESTS = {
    "k8s/base/namespace.yaml": {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {"name": "perpetua"}
    },
    "k8s/base/configmap.yaml": {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"name": "perpetua-config", "namespace": "perpetua"},
        "data": {
            "LOG_LEVEL": "INFO",
            "PERPETUA_CORS_ORIGINS": "http://localhost:3000,https://perpetua.example.com",
            "DATABASE_URL": "postgresql+psycopg://perpetua:perpetua@postgres:5432/perpetua"
        }
    },
    "k8s/base/secret.yaml": {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": "perpetua-secrets", "namespace": "perpetua"},
        "type": "Opaque",
        "stringData": {
            "PERPETUA_JWT_SECRET": "changeme-secure-production-secret-123456"
        }
    },
    "k8s/base/postgres-statefulset.yaml": {
        "apiVersion": "apps/v1",
        "kind": "StatefulSet",
        "metadata": {"name": "postgres", "namespace": "perpetua"},
        "spec": {
            "serviceName": "postgres",
            "replicas": 1,
            "selector": {"matchLabels": {"app": "postgres"}},
            "template": {
                "metadata": {"labels": {"app": "postgres"}},
                "spec": {
                    "containers": [{
                        "name": "postgres",
                        "image": "postgres:15",
                        "ports": [{"containerPort": 5432}],
                        "env": [
                            {"name": "POSTGRES_USER", "value": "perpetua"},
                            {"name": "POSTGRES_PASSWORD", "value": "perpetua"},
                            {"name": "POSTGRES_DB", "value": "perpetua"}
                        ],
                        "volumeMounts": [{"name": "postgres-data", "mountPath": "/var/lib/postgresql/data"}],
                        "resources": {
                            "requests": {"cpu": "500m", "memory": "1Gi"},
                            "limits": {"cpu": "2000m", "memory": "4Gi"}
                        }
                    }]
                }
            },
            "volumeClaimTemplates": [{
                "metadata": {"name": "postgres-data"},
                "spec": {
                    "accessModes": ["ReadWriteOnce"],
                    "resources": {"requests": {"storage": "10Gi"}}
                }
            }]
        }
    },
    "k8s/base/postgres-service.yaml": {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": "postgres", "namespace": "perpetua"},
        "spec": {
            "ports": [{"port": 5432}],
            "selector": {"app": "postgres"}
        }
    },
    "k8s/base/api-deployment.yaml": {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "perpetua-api", "namespace": "perpetua"},
        "spec": {
            "replicas": 2,
            "selector": {"matchLabels": {"app": "perpetua-api"}},
            "template": {
                "metadata": {"labels": {"app": "perpetua-api", "tier": "backend"}},
                "spec": {
                    "containers": [{
                        "name": "api",
                        "image": "perpetua:latest",
                        "ports": [{"containerPort": 8000}],
                        "envFrom": [
                            {"configMapRef": {"name": "perpetua-config"}},
                            {"secretRef": {"name": "perpetua-secrets"}}
                        ],
                        "readinessProbe": {
                            "httpGet": {"path": "/health/ready", "port": 8000},
                            "initialDelaySeconds": 5,
                            "periodSeconds": 10
                        },
                        "livenessProbe": {
                            "httpGet": {"path": "/health/live", "port": 8000},
                            "initialDelaySeconds": 10,
                            "periodSeconds": 30
                        },
                        "resources": {
                            "requests": {"cpu": "250m", "memory": "256Mi"},
                            "limits": {"cpu": "1000m", "memory": "1Gi"}
                        }
                    }]
                }
            }
        }
    },
    "k8s/base/api-service.yaml": {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": "perpetua-api", "namespace": "perpetua"},
        "spec": {
            "type": "ClusterIP",
            "ports": [{"port": 8000, "targetPort": 8000}],
            "selector": {"app": "perpetua-api"}
        }
    },
    "k8s/base/worker-deployment.yaml": {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "perpetua-worker", "namespace": "perpetua"},
        "spec": {
            "replicas": 3,
            "selector": {"matchLabels": {"app": "perpetua-worker"}},
            "template": {
                "metadata": {"labels": {"app": "perpetua-worker", "tier": "backend"}},
                "spec": {
                    "containers": [{
                        "name": "worker",
                        "image": "perpetua:latest",
                        "command": ["python", "-m", "worker.main"],
                        "envFrom": [
                            {"configMapRef": {"name": "perpetua-config"}},
                            {"secretRef": {"name": "perpetua-secrets"}}
                        ],
                        "resources": {
                            "requests": {"cpu": "500m", "memory": "512Mi"},
                            "limits": {"cpu": "2000m", "memory": "2Gi"}
                        }
                    }]
                }
            }
        }
    },
    "k8s/base/orchestrator-deployment.yaml": {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "perpetua-orchestrator", "namespace": "perpetua"},
        "spec": {
            "replicas": 2,
            "selector": {"matchLabels": {"app": "perpetua-orchestrator"}},
            "template": {
                "metadata": {"labels": {"app": "perpetua-orchestrator", "tier": "backend"}},
                "spec": {
                    "containers": [{
                        "name": "orchestrator",
                        "image": "perpetua:latest",
                        "command": ["python", "-m", "orchestrator.main"],
                        "envFrom": [
                            {"configMapRef": {"name": "perpetua-config"}},
                            {"secretRef": {"name": "perpetua-secrets"}}
                        ],
                        "resources": {
                            "requests": {"cpu": "250m", "memory": "256Mi"},
                            "limits": {"cpu": "1000m", "memory": "1Gi"}
                        }
                    }]
                }
            }
        }
    },
    "k8s/base/frontend-deployment.yaml": {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": "perpetua-frontend", "namespace": "perpetua"},
        "spec": {
            "replicas": 2,
            "selector": {"matchLabels": {"app": "perpetua-frontend"}},
            "template": {
                "metadata": {"labels": {"app": "perpetua-frontend", "tier": "frontend"}},
                "spec": {
                    "containers": [{
                        "name": "frontend",
                        "image": "perpetua-frontend:latest",
                        "ports": [{"containerPort": 3000}],
                        "env": [
                            {"name": "NEXT_PUBLIC_API_URL", "value": "https://api.perpetua.example.com"}
                        ],
                        "resources": {
                            "requests": {"cpu": "100m", "memory": "128Mi"},
                            "limits": {"cpu": "500m", "memory": "512Mi"}
                        }
                    }]
                }
            }
        }
    },
    "k8s/base/frontend-service.yaml": {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": "perpetua-frontend", "namespace": "perpetua"},
        "spec": {
            "type": "ClusterIP",
            "ports": [{"port": 3000, "targetPort": 3000}],
            "selector": {"app": "perpetua-frontend"}
        }
    },
    "k8s/base/hpa.yaml": {
        "apiVersion": "autoscaling/v2",
        "kind": "HorizontalPodAutoscaler",
        "metadata": {"name": "perpetua-worker-hpa", "namespace": "perpetua"},
        "spec": {
            "scaleTargetRef": {
                "apiVersion": "apps/v1",
                "kind": "Deployment",
                "name": "perpetua-worker"
            },
            "minReplicas": 3,
            "maxReplicas": 20,
            "metrics": [{
                "type": "Resource",
                "resource": {
                    "name": "cpu",
                    "target": {"type": "Utilization", "averageUtilization": 70}
                }
            }]
        }
    },
    "k8s/base/pdb.yaml": {
        "apiVersion": "policy/v1",
        "kind": "PodDisruptionBudget",
        "metadata": {"name": "perpetua-worker-pdb", "namespace": "perpetua"},
        "spec": {
            "minAvailable": 1,
            "selector": {"matchLabels": {"app": "perpetua-worker"}}
        }
    },
    "k8s/base/networkpolicy.yaml": {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "default-deny-all", "namespace": "perpetua"},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [{"from": [{"podSelector": {}}]}],
            "egress": [{"to": [{"podSelector": {}}]}, {"ports": [{"port": 53, "protocol": "UDP"}, {"port": 53, "protocol": "TCP"}]}]
        }
    },
    "k8s/base/ingress.yaml": {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "Ingress",
        "metadata": {
            "name": "perpetua-ingress",
            "namespace": "perpetua",
            "annotations": {
                "nginx.ingress.kubernetes.io/rewrite-target": "/"
            }
        },
        "spec": {
            "rules": [
                {
                    "host": "api.perpetua.example.com",
                    "http": {
                        "paths": [{
                            "path": "/",
                            "pathType": "Prefix",
                            "backend": {"service": {"name": "perpetua-api", "port": {"number": 8000}}}
                        }]
                    }
                },
                {
                    "host": "app.perpetua.example.com",
                    "http": {
                        "paths": [{
                            "path": "/",
                            "pathType": "Prefix",
                            "backend": {"service": {"name": "perpetua-frontend", "port": {"number": 3000}}}
                        }]
                    }
                }
            ]
        }
    }
}

for path, content in MANIFESTS.items():
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        yaml.dump(content, f, default_flow_style=False)
print("Kubernetes manifests generated.")
