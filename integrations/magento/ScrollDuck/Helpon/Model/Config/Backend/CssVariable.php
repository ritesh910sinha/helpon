<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Backend;

use Magento\Framework\App\Config\Value;
use Magento\Framework\Exception\ValidatorException;

/**
 * The name of a CSS custom property, e.g. --color-primary.
 */
class CssVariable extends Value
{
    /**
     * @return $this
     * @throws ValidatorException
     */
    public function beforeSave()
    {
        $value = trim((string) $this->getValue());
        if ($value !== '' && !preg_match('/^--[A-Za-z0-9_-]+$/', $value)) {
            throw new ValidatorException(__('The CSS variable must look like --color-primary.'));
        }
        $this->setValue($value);
        return parent::beforeSave();
    }
}
