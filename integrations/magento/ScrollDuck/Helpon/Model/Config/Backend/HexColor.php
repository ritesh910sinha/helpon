<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Backend;

use Magento\Framework\App\Config\Value;
use Magento\Framework\Exception\ValidatorException;

/**
 * Accepts #rgb or #rrggbb and stores it as lowercase #rrggbb (the format colour pickers use).
 */
class HexColor extends Value
{
    /**
     * @return $this
     * @throws ValidatorException
     */
    public function beforeSave()
    {
        $value = strtolower(trim((string) $this->getValue()));
        if ($value !== '') {
            if (preg_match('/^#([0-9a-f])([0-9a-f])([0-9a-f])$/', $value, $m)) {
                $value = '#' . $m[1] . $m[1] . $m[2] . $m[2] . $m[3] . $m[3];
            }
            if (!preg_match('/^#[0-9a-f]{6}$/', $value)) {
                throw new ValidatorException(
                    __('"%1" is not a valid colour. Use a hex colour such as #1f6feb.', $this->getData('field_config/label') ?: $this->getPath())
                );
            }
        }
        $this->setValue($value);
        return parent::beforeSave();
    }
}
