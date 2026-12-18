<?php
declare(strict_types=1);

namespace ScrollDuck\Helpon\Block\Adminhtml\System\Config;

use Magento\Config\Block\System\Config\Form\Field;
use Magento\Framework\Data\Form\Element\AbstractElement;

/**
 * Renders a config text field as the browser's native colour picker (<input type="color">).
 * No extra JavaScript; the value is still validated by the HexColor backend model.
 */
class ColorPicker extends Field
{
    /**
     * @param AbstractElement $element
     * @return string
     */
    protected function _getElementHtml(AbstractElement $element)
    {
        $element->setType('color');
        $element->setStyle('width: 64px; height: 34px; padding: 2px; cursor: pointer;');
        return parent::_getElementHtml($element);
    }
}
