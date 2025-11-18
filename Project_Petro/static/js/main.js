document.addEventListener('DOMContentLoaded', function() {
    // Encontra o botão que controla o menu de cadastros
    const toggleButton = document.querySelector('.submenu-toggle');
    // Encontra o container do submenu
    const submenu = document.getElementById('submenu-cadastros');

    // Verifica se os elementos existem na página antes de continuar
    if (toggleButton && submenu) {
        // Adiciona um "ouvinte de evento" para o clique no botão
        toggleButton.addEventListener('click', function() {
            // Alterna a classe 'is-hidden', fazendo o submenu aparecer ou desaparecer
            submenu.classList.toggle('is-hidden');
        });
    }
});
