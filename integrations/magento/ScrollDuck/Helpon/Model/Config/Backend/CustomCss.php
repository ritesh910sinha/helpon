<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Model\Config\Backend;

use Magento\Framework\App\Config\Value;
use Magento\Framework\Exception\ValidatorException;

/**
 * Custom CSS for the widget. It is applied as CSS text inside the widget's Shadow DOM,
 * so it can only style the chat; HTML-like content is refused to keep it plainly CSS.
 */
class CustomCss extends Value
{
    private const MAX_LENGTH = 20000;

    /**
     * @return $this
     * @throws ValidatorException
     */
    public function beforeSave()
    {
        $value = trim((string) $this->getValue());
        if (strlen($value) > self::MAX_LENGTH) {
            throw new ValidatorException(__('Custom CSS can be at most %1 characters.', self::MAX_LENGTH));
        }
        if (strpos($value, '<') !== false) {
            throw new ValidatorException(__('Custom CSS cannot contain "<". Enter CSS rules only.'));
        }
        $this->setValue($value);
        return parent::beforeSave();
    }
}
