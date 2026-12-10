const path = require('path');
const mix = require('laravel-mix');
const ESLintPlugin = require('eslint-webpack-plugin');
const WebpackNotifierPlugin = require('webpack-notifier');
require('custom-env').env('', './');
require('laravel-mix-stylelint');

mix.disableNotifications();
mix.setPublicPath('/');

mix.options({
  hmrOptions: {
    host: process.env.MIX_HRM_HOST,
    port: process.env.MIX_HRM_PORT,
  },
	processCssUrls: false,
	postCss: [
		require('autoprefixer')({ cascade: false }),
	],
	terser: {
		extractComments: false,
	},
});

mix.webpackConfig({
  stats: {
    children: true,
  },
  module: {
    rules: [
      {
        test: /\.ts$/,
        loader: 'ts-loader',
        exclude: /node_modules/,
      },
    ],
  },
  plugins: [
    new ESLintPlugin({
      fix: false,
      cache: false,
      extensions: ['ts'],
    }),
    new WebpackNotifierPlugin({
      alwaysNotify: true,
      title: 'Webpack',
      emoji: true,
    }),
  ],
  resolve: {
    extensions: ['*', '*.js', '*.jsx', '.ts', '.js', '.json', '*.scss'],
  },
});

mix.stylelint({
  context: './resources/sass/app',
  configFile: path.join(__dirname, '.stylelintrc.js'),
  exclude: [],
});

mix.sass('./resources/sass/app/app.scss', '../assets/css/bundle.css').sourceMaps();
mix.js('./resources/ts/app/app.ts', '../assets/js/bundle.js').sourceMaps();

mix.browserSync({
  'proxy': process.env.MIX_HRM_HOST,
	'port': process.env.MIX_HRM_BROWSERSYNC_PORT,
	'open': false,
	'watch': true,
	'files': [
		'./**/*.php',
		'./assets/icons/**/*.svg',
		'./assets/images/**/*.jpg',
		'./assets/images/**/*.svg',
		'./assets/images/**/*.png',
	],
	'reloadDelay': 200,
});

if (mix.inProduction()) {
  mix.version();
} else {
  // Uses inline source-maps on development
  mix.webpackConfig({
    devtool: 'inline-source-map'
  });
}
