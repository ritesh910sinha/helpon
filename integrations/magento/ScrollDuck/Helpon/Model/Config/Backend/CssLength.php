<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Backend;

use Magento\Framework\App\Config\Value;
use Magento\Framework\Exception\ValidatorException;

/**
 * A CSS length such as 14px, 0.875rem, 70vh or 100%. Empty means "use the default".
 */
class CssLength extends Value
{
    /**
     * @return $this
     * @throws ValidatorException
     */
    public function beforeSave()
    {
        $value = strtolower(trim((string) $this->getValue()));
        if ($value !== '' && !preg_match('/^\d+(\.\d+)?(px|rem|em|%|vh|vw)$/', $value)) {
            throw new ValidatorException(
                __('"%1" must be a CSS length such as 14px, 1rem or 70vh.', $this->getData('field_config/label') ?: $this->getPath())
            );
        }
        $this->setValue($value);
        return parent::beforeSave();
    }
}
