<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Csp;

use ScrollDuck\Helpon\Model\Config;
use Magento\Csp\Api\PolicyCollectorInterface;
use Magento\Csp\Model\Policy\FetchPolicy;

/**
 * Adds the configured Helpon host to script-src and connect-src.
 */
class HelponPolicyCollector implements PolicyCollectorInterface
{
    public function __construct(private readonly Config $config)
    {
    }

    public function collect(array $defaultPolicies = []): array
    {
        $policies = $defaultPolicies;
        if (!$this->config->isEnabled()) {
            return $policies;
        }
        $parts = parse_url($this->config->getApiUrl());
        if (empty($parts['scheme']) || empty($parts['host'])) {
            return $policies;
        }
        $host = $parts['scheme'] . '://' . $parts['host'] . (isset($parts['port']) ? ':' . $parts['port'] : '');
        foreach (['script-src', 'connect-src'] as $policyId) {
            $policies[] = new FetchPolicy($policyId, false, [$host]);
        }
        return $policies;
    }
}
